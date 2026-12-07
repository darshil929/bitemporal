"""A person's own account: the display name and theme they choose, their password and sessions."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import anyio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db.database import Database
from api.services.device_names import device_name
from api.services.passwords import PasswordProblem, hash_password, password_problem, verify
from api.services.sessions import Role, SignedInUser
from api.services.sign_in import CANDIDATE, CLEAR_FAILURES, record_wrong_password, running_pause

Theme = Literal["light", "dark"]
PasswordChangeRefusal = Literal["wrong_password", "paused"] | PasswordProblem

# An account no theme has been chosen for has no settings row and reads light.
DEFAULT_THEME: Theme = "light"

ACCOUNT = text(
    "select users.username, users.display_name, users.role,"
    " coalesce(settings.theme, :default_theme) as theme"
    " from app_user as users left join user_setting as settings on settings.owner_id = users.id"
    " where users.id = :id"
)
RENAME = text("update app_user set display_name = :display_name where id = :id")
CHOOSE_THEME = text(
    "insert into user_setting (owner_id, theme) values (:id, :theme)"
    " on conflict (owner_id) do update set theme = excluded.theme, updated_at = now()"
)
NEW_PASSWORD = text("update app_user set password_hash = :hash where id = :id")
# A session past its idle or maximum limit is recorded as ended only once its cookie returns, so a
# running session is one still within both.
RUNNING = (
    "sessions.ended_at is null"
    " and sessions.last_seen_at + make_interval(mins => settings.session_idle_minutes) > now()"
    " and sessions.created_at + make_interval(hours => settings.session_max_hours) > now()"
)
END_OTHER_SESSIONS = text(
    "update app_session as sessions set ended_at = now(), ended_reason = 'signed_out_elsewhere'"
    " from app_setting as settings"
    f" where sessions.owner_id = :owner and sessions.id <> :current and {RUNNING}"
    " returning sessions.id"
)
# The session the request came in on first, then the most recently used. Row security lets an admin
# read every session, so the person is named.
SESSIONS = text(
    "select sessions.id, sessions.user_agent_summary, sessions.created_at, sessions.last_seen_at,"
    " sessions.id = :current as is_current"
    " from app_session as sessions cross join app_setting as settings"
    f" where sessions.owner_id = :owner and {RUNNING}"
    " order by is_current desc, sessions.last_seen_at desc, sessions.id desc"
)


@dataclass(frozen=True)
class Account:
    username: str
    display_name: str
    role: Role
    theme: Theme


@dataclass(frozen=True)
class OwnSession:
    id: int
    device: str
    signed_in_at: datetime
    last_used_at: datetime
    is_current: bool


@dataclass
class PasswordChangeRefused(Exception):
    """A new password the rule does not admit, a wrong current password, or a pause in force."""

    reason: PasswordChangeRefusal
    paused_until: datetime | None = None


async def _account(transaction: AsyncSession, owner: int) -> Account:
    values = {"id": owner, "default_theme": DEFAULT_THEME}
    return Account(*(await transaction.execute(ACCOUNT, values)).one())


async def own_account(database: Database, user: SignedInUser) -> Account:
    async with database.transaction(user.id) as transaction:
        return await _account(transaction, user.id)


async def change_own_account(
    database: Database, user: SignedInUser, display_name: str | None, theme: Theme | None
) -> Account:
    """Change the person's display name or theme; a username and a role are an admin's to change."""
    async with database.transaction(user.id) as transaction:
        if display_name is not None:
            await transaction.execute(RENAME, {"id": user.id, "display_name": display_name})
        if theme is not None:
            await transaction.execute(CHOOSE_THEME, {"id": user.id, "theme": theme})
        return await _account(transaction, user.id)


async def change_own_password(
    database: Database, user: SignedInUser, current_password: str, new_password: str
) -> int:
    """Replace the person's password once the current one is given, ending their other running
    sessions and keeping this one; the count ended. A wrong current password counts toward the
    same pause as a wrong one at sign-in, and a new password the rule refuses counts nothing."""
    if problem := password_problem(new_password, user.username, user.display_name):
        raise PasswordChangeRefused(problem)
    async with database.transaction(user.id) as transaction:
        candidate = (await transaction.execute(CANDIDATE, {"username": user.username})).one()
    if paused_until := running_pause(candidate):
        raise PasswordChangeRefused("paused", paused_until)
    matches, _ = await verify(current_password, candidate.password_hash)
    if not matches:
        until = await record_wrong_password(database, candidate)
        raise PasswordChangeRefused("paused" if until else "wrong_password", until)
    hashed = await anyio.to_thread.run_sync(hash_password, new_password)
    async with database.transaction(user.id) as transaction:
        await transaction.execute(CLEAR_FAILURES, {"id": user.id})
        await transaction.execute(NEW_PASSWORD, {"id": user.id, "hash": hashed})
        return await _end_other_sessions(transaction, user)


async def _end_other_sessions(transaction: AsyncSession, user: SignedInUser) -> int:
    values = {"owner": user.id, "current": user.session_id}
    return len((await transaction.execute(END_OTHER_SESSIONS, values)).all())


async def own_sessions(database: Database, user: SignedInUser) -> tuple[OwnSession, ...]:
    """The person's running sessions, the one the request came in on first."""
    values = {"owner": user.id, "current": user.session_id}
    async with database.transaction(user.id) as transaction:
        found = (await transaction.execute(SESSIONS, values)).all()
    return tuple(
        OwnSession(
            session.id,
            device_name(session.user_agent_summary),
            session.created_at,
            session.last_seen_at,
            session.is_current,
        )
        for session in found
    )


async def end_other_sessions(database: Database, user: SignedInUser) -> int:
    """End the person's other running sessions, keeping this one; the count ended."""
    async with database.transaction(user.id) as transaction:
        return await _end_other_sessions(transaction, user)
