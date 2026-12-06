"""A person's own account: the display name and theme they choose."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db.database import Database
from api.services.sessions import Role, SignedInUser

Theme = Literal["light", "dark"]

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


@dataclass(frozen=True)
class Account:
    username: str
    display_name: str
    role: Role
    theme: Theme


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
