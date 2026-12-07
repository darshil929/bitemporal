"""The signed-in person's own account."""

from fastapi import APIRouter, HTTPException, status

from api.dependencies import DatabaseDependency, SignedInDependency
from api.schemas.account_settings import (
    OwnAccountChangeRequest,
    OwnAccountResponse,
    OwnSessionResponse,
    PasswordChangedResponse,
    PasswordChangeRefused,
    PasswordChangeRefusedResponse,
    PasswordChangeRequest,
    SessionsEndedResponse,
)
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


@router.post(
    "/password",
    responses={status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": PasswordChangeRefusedResponse}},
)
async def change_own_password(
    body: PasswordChangeRequest, user: SignedInDependency, database: DatabaseDependency
) -> PasswordChangedResponse:
    """Replace the person's password, ending their other running sessions."""
    try:
        ended = await account_settings.change_own_password(
            database, user, body.current_password, body.new_password
        )
    except account_settings.PasswordChangeRefused as refused:
        detail = PasswordChangeRefused.model_validate(refused, from_attributes=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail.model_dump(mode="json")
        ) from refused
    return PasswordChangedResponse(other_sessions_ended=ended)


@router.get("/sessions")
async def own_sessions(
    user: SignedInDependency, database: DatabaseDependency
) -> list[OwnSessionResponse]:
    """The person's running sessions, the one the request came in on first."""
    found = await account_settings.own_sessions(database, user)
    return [OwnSessionResponse.model_validate(session) for session in found]


@router.post("/sessions/end-others")
async def end_other_sessions(
    user: SignedInDependency, database: DatabaseDependency
) -> SessionsEndedResponse:
    """Sign out every running session of the person's but the one the request came in on."""
    ended = await account_settings.end_other_sessions(database, user)
    return SessionsEndedResponse(other_sessions_ended=ended)
