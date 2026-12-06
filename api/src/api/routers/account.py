"""The signed-in person's own account."""

from fastapi import APIRouter, status

from api.dependencies import DatabaseDependency, SignedInDependency
from api.schemas.account_settings import OwnAccountChangeRequest, OwnAccountResponse
from api.schemas.sessions import NotSignedInResponse
from api.services import account_settings

router = APIRouter(
    prefix="/account",
    tags=["account"],
    responses={status.HTTP_401_UNAUTHORIZED: {"model": NotSignedInResponse}},
)


@router.get("")
async def own_account(user: SignedInDependency, database: DatabaseDependency) -> OwnAccountResponse:
    """The person's names, role and theme, light where none was chosen."""
    return OwnAccountResponse.model_validate(await account_settings.own_account(database, user))


@router.patch("")
async def change_own_account(
    body: OwnAccountChangeRequest, user: SignedInDependency, database: DatabaseDependency
) -> OwnAccountResponse:
    """Change the person's display name or theme."""
    changed = await account_settings.change_own_account(
        database, user, body.display_name, body.theme
    )
    return OwnAccountResponse.model_validate(changed)
