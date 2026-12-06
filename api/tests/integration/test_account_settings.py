"""A person's own account: their display name and theme, and no one else's."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import psycopg
import pytest
from psycopg.rows import namedtuple_row

from api.config import ApiSettings
from api.main import create_app
from fixtures.database import MIGRATION_SCHEMA

pytestmark = pytest.mark.anyio

SAME_ORIGIN = {"Sec-Fetch-Site": "same-origin"}
READER = {"username": "reader", "display_name": "Reader", "role": "member", "theme": "light"}


def stored(dsn: str) -> Any:
    with psycopg.connect(
        dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public", row_factory=namedtuple_row
    ) as owner:
        return owner.execute("select * from app_user where username = 'reader'").fetchone()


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
