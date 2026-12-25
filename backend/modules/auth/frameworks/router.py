"""FastAPI router for the auth module — Layer 4.

Thin glue. Validates request bodies, calls the controller, returns the
presenter's response wrapped in the shared ``{data, meta}`` envelope.

The refresh token is never in a request or response body: login/signup/refresh
set it as an HttpOnly cookie, and refresh/logout read it from there (ADR-017).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

from ..entities.exceptions import RefreshTokenRevokedError
from ..interface_adapters.controllers import (
    GetMeController,
    LoginController,
    LogoutController,
    RefreshTokensController,
    SignUpController,
)
from ..interface_adapters.presenters import AuthPresenter
from ..use_cases.get_me import GetMeUseCase
from ..use_cases.login import LoginUseCase
from ..use_cases.logout import LogoutUseCase
from ..use_cases.refresh_tokens import RefreshTokensUseCase
from ..use_cases.sign_up import SignUpUseCase
from .cookies import (
    clear_refresh_cookie,
    read_refresh_cookie,
    require_json_request,
    set_refresh_cookie,
)
from .dependencies import (
    get_get_me_use_case,
    get_login_use_case,
    get_logout_use_case,
    get_refresh_tokens_use_case,
    get_sign_up_use_case,
)

router = APIRouter(prefix="/auth", tags=["auth"])


# ---- Request bodies ---------------------------------------------------------


class SignUpRequest(BaseModel):
    """Body for ``POST /auth/signup``."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    full_name: str | None = Field(default=None, max_length=120)
    workspace_name: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    """Body for ``POST /auth/login``."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    workspace_id: UUID | None = Field(
        default=None,
        description="Scope the token to this workspace. Defaults to the user's oldest workspace.",
    )


class RefreshRequest(BaseModel):
    """Body for ``POST /auth/refresh``. The refresh token itself comes from the cookie."""

    workspace_id: UUID | None = Field(
        default=None,
        description="Switch to this workspace. Defaults to the user's oldest workspace.",
    )


# ---- Endpoints --------------------------------------------------------------


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_json_request)],
)
async def sign_up(
    body: SignUpRequest,
    response: Response,
    use_case: Annotated[SignUpUseCase, Depends(get_sign_up_use_case)],
) -> dict:
    """Register a new user, provision their default workspace, start a session."""
    controller = SignUpController(use_case)
    output = await controller.handle(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        workspace_name=body.workspace_name,
    )
    set_refresh_cookie(
        response, output.tokens.refresh_token, output.tokens.refresh_token_expires_at
    )
    return envelope(AuthPresenter.sign_up(output).model_dump(mode="json"))


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_json_request)],
)
async def login(
    body: LoginRequest,
    response: Response,
    use_case: Annotated[LoginUseCase, Depends(get_login_use_case)],
) -> dict:
    """Authenticate the caller, return a workspace-scoped access token, set the refresh cookie."""
    controller = LoginController(use_case)
    output = await controller.handle(
        email=body.email, password=body.password, workspace_id=body.workspace_id
    )
    set_refresh_cookie(
        response, output.tokens.refresh_token, output.tokens.refresh_token_expires_at
    )
    return envelope(AuthPresenter.login(output).model_dump(mode="json"))


@router.post(
    "/refresh",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_json_request)],
)
async def refresh_tokens(
    body: RefreshRequest,
    request: Request,
    response: Response,
    use_case: Annotated[RefreshTokensUseCase, Depends(get_refresh_tokens_use_case)],
) -> dict:
    """Rotate the refresh cookie and return a new access token.

    Send ``{}`` (or ``{"workspace_id": ...}`` to switch workspace) as JSON.
    """
    raw_refresh = read_refresh_cookie(request)
    if raw_refresh is None:
        raise RefreshTokenRevokedError("No refresh token cookie")
    controller = RefreshTokensController(use_case)
    output = await controller.handle(refresh_token=raw_refresh, workspace_id=body.workspace_id)
    set_refresh_cookie(
        response, output.tokens.refresh_token, output.tokens.refresh_token_expires_at
    )
    return envelope(AuthPresenter.refresh(output).model_dump(mode="json"))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_json_request)],
)
async def logout(
    request: Request,
    use_case: Annotated[LogoutUseCase, Depends(get_logout_use_case)],
) -> Response:
    """Revoke the refresh cookie's token and clear the cookie. Idempotent; always 204.

    Needs no access token, so it works after the access token has expired.
    Send ``{}`` as JSON.
    """
    raw_refresh = read_refresh_cookie(request)
    if raw_refresh is not None:
        await LogoutController(use_case).handle(refresh_token=raw_refresh)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response)
    return response


@router.get("/me", status_code=status.HTTP_200_OK)
async def get_me(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[GetMeUseCase, Depends(get_get_me_use_case)],
) -> dict:
    """Return the profile of the authenticated caller."""
    controller = GetMeController(use_case)
    output = await controller.handle(user_id=current_user.user_id)
    return envelope(AuthPresenter.me(output).model_dump(mode="json"))
