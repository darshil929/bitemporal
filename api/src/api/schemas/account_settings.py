"""Bodies of the signed-in person's own account."""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.services.account_settings import Theme
from api.services.sessions import Role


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
