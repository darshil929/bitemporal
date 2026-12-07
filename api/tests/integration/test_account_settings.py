"""A person's own account: their display name, theme, password and sessions, and no one else's."""

import base64
import hashlib
import secrets
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import psycopg
import pytest
from psycopg.rows import namedtuple_row

from api.config import ApiSettings
from api.main import create_app
from api.services.passwords import PASSWORDS, hash_password
from fixtures.database import MIGRATION_SCHEMA

pytestmark = pytest.mark.anyio

SAME_ORIGIN = {"Sec-Fetch-Site": "same-origin"}
READER = {"username": "reader", "display_name": "Reader", "role": "member", "theme": "light"}
COOKIE = "__Host-bitemporal_session"
PASSWORD = "a long passphrase of five words"
NEW_PASSWORD = "another passphrase, six words long"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0"
# Another session of an account's, started and last used the given time ago.
SESSION = (
    "insert into app_session (owner_id, token_hash, created_at, last_seen_at, user_agent_summary)"
    " select id, %s, now() - %s, now() - %s, %s from app_user where username = %s"
)


def stored(dsn: str) -> Any:
    with psycopg.connect(
        dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public", row_factory=namedtuple_row
    ) as owner:
        return owner.execute(
            "select *, now() as now from app_user where username = 'reader'"
        ).fetchone()


@pytest.fixture
async def api(migrated_settings: ApiSettings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(migrated_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
            yield client


@pytest.fixture
def reader(member_headers: dict[str, str]) -> dict[str, str]:
    """The first member's session, sent as from the application's own pages."""
    return member_headers | SAME_ORIGIN


async def test_a_person_reads_their_own_account_light_until_chosen(
    api: httpx.AsyncClient, reader: dict[str, str]
) -> None:
    response = await api.get("/account", headers=reader)

    assert (response.status_code, response.json()) == (200, READER)


async def test_a_person_changes_their_own_name_and_theme_alone(
    api: httpx.AsyncClient, reader: dict[str, str], other_member_headers: dict[str, str]
) -> None:
    changed = await api.patch(
        "/account", json={"display_name": "R", "theme": "dark"}, headers=reader
    )
    renamed = await api.patch("/account", json={"display_name": "Reader S"}, headers=reader)
    read_again = await api.get("/account", headers=reader)
    other = await api.get("/account", headers=other_member_headers)

    assert changed.json() == READER | {"display_name": "R", "theme": "dark"}
    assert (
        renamed.json()
        == read_again.json()
        == READER | {"display_name": "Reader S", "theme": "dark"}
    )
    assert other.json() == READER | {"username": "ravi", "display_name": "Ravi"}


@pytest.mark.parametrize(
    "body", [{}, {"display_name": ""}, {"theme": "sepia"}, {"role": "admin"}, {"username": "x"}]
)
async def test_a_change_naming_no_name_or_theme_is_refused(
    api: httpx.AsyncClient, reader: dict[str, str], body: dict[str, str], postgres_dsn: str
) -> None:
    refused = await api.patch("/account", json=body, headers=reader)

    account = stored(postgres_dsn)
    assert refused.status_code == 422
    assert (account.username, account.display_name, account.role) == ("reader", "Reader", "member")


async def test_a_temporary_password_holder_reaches_no_account_settings(
    api: httpx.AsyncClient, reader: dict[str, str], postgres_dsn: str
) -> None:
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as owner:
        owner.execute("update app_user set must_change_password = true where username = 'reader'")

    read = await api.get("/account", headers=reader)
    change = await api.patch("/account", json={"theme": "dark"}, headers=reader)

    refused = {"detail": {"reason": "password_change_required"}}
    assert (read.status_code, read.json()) == (change.status_code, change.json()) == (403, refused)


def as_owner(dsn: str, statement: str, values: tuple[Any, ...] = ()) -> None:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as owner:
        owner.execute(statement, values)


def another_session(
    dsn: str,
    started: timedelta,
    seen: timedelta,
    agent: str | None = None,
    username: str = "reader",
) -> dict[str, str]:
    token = secrets.token_bytes(32)
    as_owner(dsn, SESSION, (hashlib.sha256(token).digest(), started, seen, agent, username))
    return {"Cookie": f"{COOKIE}={base64.urlsafe_b64encode(token).rstrip(b'=').decode()}"}


@pytest.fixture
def holder(reader: dict[str, str], postgres_dsn: str) -> dict[str, str]:
    """The first member's session, their password set."""
    update = "update app_user set password_hash = %s where username = 'reader'"
    as_owner(postgres_dsn, update, (hash_password(PASSWORD),))
    return reader


async def change_password(
    api: httpx.AsyncClient, headers: dict[str, str], current: str, new: str = NEW_PASSWORD
) -> httpx.Response:
    body = {"current_password": current, "new_password": new}
    return await api.post("/account/password", json=body, headers=headers)


async def test_the_current_password_admits_a_new_one_and_ends_other_running_sessions(
    api: httpx.AsyncClient,
    holder: dict[str, str],
    other_member_headers: dict[str, str],
    postgres_dsn: str,
) -> None:
    running = another_session(postgres_dsn, timedelta(hours=1), timedelta(minutes=5))
    lapsed = another_session(postgres_dsn, timedelta(hours=5), timedelta(hours=3))
    as_owner(postgres_dsn, "update app_user set failed_sign_ins = 3 where username = 'reader'")

    changed = await change_password(api, holder, PASSWORD)
    failures = stored(postgres_dsn).failed_sign_ins
    this = await api.get("/account", headers=holder)
    other = await api.get("/account", headers=other_member_headers)
    elsewhere = await api.get("/session", headers=running)
    idle = await api.get("/session", headers=lapsed)
    body = {"username": "reader", "password": NEW_PASSWORD}
    signed_in = await api.post("/auth/sign-in", json=body, headers=SAME_ORIGIN)

    assert (changed.status_code, changed.json()) == (200, {"other_sessions_ended": 1})
    assert failures == 0
    assert this.status_code == other.status_code == signed_in.status_code == 200
    assert elsewhere.json()["detail"]["reason"] == "signed_out_elsewhere"
    assert idle.json()["detail"]["reason"] == "idle"


async def test_a_wrong_current_password_counts_toward_the_sign_in_pause(
    api: httpx.AsyncClient, holder: dict[str, str], postgres_dsn: str
) -> None:
    answers = [await change_password(api, holder, "not the password at all") for _ in range(5)]
    right = await change_password(api, holder, PASSWORD)
    body = {"username": "reader", "password": PASSWORD}
    signing_in = await api.post("/auth/sign-in", json=body, headers=SAME_ORIGIN)

    account = stored(postgres_dsn)
    wrong = {"detail": {"reason": "wrong_password", "paused_until": None}}
    assert [answer.status_code for answer in answers] == [422] * 5
    assert [answer.json() for answer in answers[:4]] == [wrong] * 4
    assert answers[4].json()["detail"]["reason"] == right.json()["detail"]["reason"] == "paused"
    assert signing_in.json()["detail"]["reason"] == "paused"
    assert account.failed_sign_ins == 5
    assert account.sign_in_paused_until - account.now <= timedelta(minutes=1)
    assert PASSWORDS.verify(PASSWORD, account.password_hash)


@pytest.mark.parametrize(
    ("new_password", "reason"),
    [("fourteen chars", "too_short"), ("the reader's own passphrase", "contains_a_name")],
)
async def test_a_new_password_the_rule_refuses_counts_no_wrong_password(
    api: httpx.AsyncClient,
    holder: dict[str, str],
    postgres_dsn: str,
    new_password: str,
    reason: str,
) -> None:
    refused = await change_password(api, holder, "not the password at all", new_password)

    detail = {"reason": reason, "paused_until": None}
    assert (refused.status_code, refused.json()) == (422, {"detail": detail})
    assert stored(postgres_dsn).failed_sign_ins == 0


async def test_a_person_lists_their_own_running_sessions_this_one_first(
    api: httpx.AsyncClient,
    reader: dict[str, str],
    other_member_headers: dict[str, str],
    postgres_dsn: str,
) -> None:
    another_session(postgres_dsn, timedelta(hours=2), timedelta(minutes=5), FIREFOX)
    another_session(postgres_dsn, timedelta(hours=5), timedelta(hours=3), FIREFOX)
    another_session(postgres_dsn, timedelta(hours=13), timedelta(minutes=1), FIREFOX)
    signed_out = another_session(postgres_dsn, timedelta(hours=1), timedelta(minutes=1), FIREFOX)
    await api.post("/auth/sign-out", headers=signed_out | SAME_ORIGIN)

    listed = await api.get("/account/sessions", headers=reader)
    other = await api.get("/account/sessions", headers=other_member_headers)

    sessions = listed.json()
    assert listed.status_code == 200
    assert [(session["device"], session["is_current"]) for session in sessions] == [
        ("Unknown browser", True),
        ("Firefox on Windows", False),
    ]
    assert sessions[1]["signed_in_at"] < sessions[1]["last_used_at"]
    assert [session["is_current"] for session in other.json()] == [True]


async def test_an_admin_lists_their_own_sessions_alone(
    api: httpx.AsyncClient, admin_headers: dict[str, str], reader: dict[str, str]
) -> None:
    listed = await api.get("/account/sessions", headers=admin_headers)

    assert [session["is_current"] for session in listed.json()] == [True]


async def test_ending_the_other_sessions_keeps_this_one_and_another_person_s(
    api: httpx.AsyncClient,
    reader: dict[str, str],
    other_member_headers: dict[str, str],
    postgres_dsn: str,
) -> None:
    running = another_session(postgres_dsn, timedelta(hours=1), timedelta(minutes=5), FIREFOX)
    lapsed = another_session(postgres_dsn, timedelta(hours=5), timedelta(hours=3), FIREFOX)

    ended = await api.post("/account/sessions/end-others", headers=reader)
    listed = await api.get("/account/sessions", headers=reader)
    elsewhere = await api.get("/session", headers=running)
    idle = await api.get("/session", headers=lapsed)
    other = await api.get("/session", headers=other_member_headers)

    assert (ended.status_code, ended.json()) == (200, {"other_sessions_ended": 1})
    assert [session["is_current"] for session in listed.json()] == [True]
    assert elsewhere.json()["detail"]["reason"] == "signed_out_elsewhere"
    assert idle.json()["detail"]["reason"] == "idle"
    assert other.status_code == 200


async def test_a_chosen_theme_comes_with_the_session_read_and_the_sign_in_answer(
    api: httpx.AsyncClient, holder: dict[str, str], other_member_headers: dict[str, str]
) -> None:
    await api.patch("/account", json={"theme": "dark"}, headers=holder)

    session = await api.get("/session", headers=holder)
    other = await api.get("/session", headers=other_member_headers)
    body = {"username": "reader", "password": PASSWORD}
    signed_in = await api.post("/auth/sign-in", json=body, headers=SAME_ORIGIN)

    assert session.json()["theme"] == signed_in.json()["theme"] == "dark"
    assert other.json()["theme"] == "light"
