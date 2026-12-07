"""Bodies of the signed-in person's own account."""

from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.services.account_settings import PasswordChangeRefusal
from api.services.sessions import Role, Theme


class OwnAccountResponse(BaseModel):
    """The person's names, role and theme."""

    model_config = ConfigDict(from_attributes=True)

    username: str
    display_name: str
    role: Role
    theme: Theme


class OwnAccountChangeRequest(BaseModel):
    """A new display name or theme; at least one."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    theme: Theme | None = None

    @model_validator(mode="after")
    def names_a_change(self) -> Self:
        if self.display_name is None and self.theme is None:
            raise ValueError("a change names a display name or a theme")
        return self


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class PasswordChangedResponse(BaseModel):
    other_sessions_ended: int


class PasswordChangeRefused(BaseModel):
    """Why a password change was refused, and until when where a pause is in force."""

    reason: PasswordChangeRefusal
    paused_until: datetime | None


class PasswordChangeRefusedResponse(BaseModel):
    detail: PasswordChangeRefused


class OwnSessionResponse(BaseModel):
    """A running session of the person's: the device, when it signed in and was last used, and
    whether the request came in on it."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    device: str
    signed_in_at: datetime
    last_used_at: datetime
    is_current: bool


class SessionsEndedResponse(BaseModel):
    other_sessions_ended: int
