"""Signing in with a password, and the pause that slows repeated wrong ones."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db.database import Database
from api.services.passwords import unmatched_hash, verify
from api.services.sessions import DEFAULT_THEME, SignedInUser, new_token

# Wrong passwords allowed before the first pause; each one after it doubles the pause, up to the
# longest. Attempts during a pause are refused unchecked and uncounted, so no one keeps another
# person paused for longer than the longest pause.
FREE_FAILURES = 4
FIRST_PAUSE = timedelta(minutes=1)
LONGEST_PAUSE = timedelta(hours=1)

# The start of the browser's User-Agent kept with the session, enough to tell devices apart.
USER_AGENT_LENGTH = 200

SignInRefusal = Literal["wrong_credentials", "paused", "disabled", "temporary_password_expired"]

CANDIDATE = text("select *, now() as now from sign_in_candidate(:username)")
RECORD_FAILURE = text("select record_failed_sign_in(:account, :until)")
START = text(
    "insert into app_session (owner_id, token_hash, user_agent_summary)"
    " values (:owner, :token, :agent) returning id"
)
CLEAR_FAILURES = text(
    "update app_user set failed_sign_ins = 0, sign_in_paused_until = null"
    " where id = :id and (failed_sign_ins > 0 or sign_in_paused_until is not null)"
)
REHASH = text("update app_user set password_hash = :hash where id = :id")
ACCOUNT = text(
    "select users.id, users.username, users.display_name, users.role,"
    " users.must_change_password, settings.session_max_hours,"
    " coalesce(chosen.theme, :default_theme) as theme"
    " from app_user as users cross join app_setting as settings"
    " left join user_setting as chosen on chosen.owner_id = users.id"
    " where users.id = :id"
)


@dataclass
class SignInRefused(Exception):
    reason: SignInRefusal
    paused_until: datetime | None = None


@dataclass(frozen=True)
class SignedIn:
    user: SignedInUser
    cookie: str
    max_hours: int


def pause_after(failures: int) -> timedelta | None:
    """How long sign-in pauses after this many consecutive wrong passwords."""
    if failures <= FREE_FAILURES:
        return None
    return min(FIRST_PAUSE * (1 << (failures - FREE_FAILURES - 1)), LONGEST_PAUSE)


def running_pause(candidate: Row[Any]) -> datetime | None:
    """When the pause in force on the candidate's account ends, or None where none is."""
    until: datetime | None = candidate.sign_in_paused_until
    return until if until is not None and until > candidate.now else None


async def record_wrong_password(database: Database, candidate: Row[Any]) -> datetime | None:
    """Count a wrong password against the candidate's account; when the pause it starts ends."""
    pause = pause_after(candidate.failed_sign_ins + 1)
    until = candidate.now + pause if pause else None
    async with database.transaction() as transaction:
        await transaction.execute(RECORD_FAILURE, {"account": candidate.id, "until": until})
    return until


async def sign_in(
    database: Database, username: str, password: str, user_agent: str | None
) -> SignedIn:
    """A new session for the account the password opens. A wrong username and a wrong password are
    refused alike; a disabled account, or a temporary password past its day, is named only once the
    password is right."""
    async with database.transaction() as transaction:
        candidate = (await transaction.execute(CANDIDATE, {"username": username})).one_or_none()
    if candidate is None:
        await verify(password, unmatched_hash())
        raise SignInRefused("wrong_credentials")
    if paused_until := running_pause(candidate):
        raise SignInRefused("paused", paused_until)

    matches, rehashed = await verify(password, candidate.password_hash)
    if not matches:
        until = await record_wrong_password(database, candidate)
        raise SignInRefused("paused", until) if until else SignInRefused("wrong_credentials")
    if candidate.disabled_at is not None:
        raise SignInRefused("disabled")
    expires = candidate.temporary_password_expires_at
    if candidate.must_change_password and expires is not None and expires <= candidate.now:
        raise SignInRefused("temporary_password_expired")

    async with database.transaction(candidate.id) as transaction:
        await transaction.execute(CLEAR_FAILURES, {"id": candidate.id})
        if rehashed is not None:
            await transaction.execute(REHASH, {"id": candidate.id, "hash": rehashed})
        return await open_session(transaction, candidate.id, user_agent)


async def open_session(transaction: AsyncSession, owner: int, user_agent: str | None) -> SignedIn:
    """A new session for the account, in a transaction acting for it."""
    cookie, token_hash = new_token()
    agent = user_agent[:USER_AGENT_LENGTH] if user_agent else None
    values = {"owner": owner, "token": token_hash, "agent": agent}
    session = (await transaction.execute(START, values)).scalar_one()
    account = (
        await transaction.execute(ACCOUNT, {"id": owner, "default_theme": DEFAULT_THEME})
    ).one()
    person = SignedInUser(
        account.id,
        account.username,
        account.display_name,
        account.role,
        account.must_change_password,
        theme=account.theme,
        session_id=session,
    )
    return SignedIn(person, cookie, account.session_max_hours)
