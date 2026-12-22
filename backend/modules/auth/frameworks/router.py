"""FastAPI router for the auth module — Layer 4.

Thin glue. Validates request bodies, calls the controller, returns the
presenter's response wrapped in the shared ``{data, meta}`` envelope.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, EmailStr, Field

from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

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
    """Body for ``POST /auth/refresh``."""

    refresh_token: str = Field(min_length=1, max_length=1024)
    workspace_id: UUID | None = Field(
        default=None,
        description="Switch to this workspace. Defaults to the user's oldest workspace.",
    )


class LogoutRequest(BaseModel):
    """Body for ``POST /auth/logout``."""

    refresh_token: str = Field(min_length=1, max_length=1024)


# ---- Endpoints --------------------------------------------------------------


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def sign_up(
    body: SignUpRequest,
    use_case: Annotated[SignUpUseCase, Depends(get_sign_up_use_case)],
) -> dict:
    """Register a new user, provision their default workspace, return tokens."""
    controller = SignUpController(use_case)
    output = await controller.handle(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        workspace_name=body.workspace_name,
    )
    return envelope(AuthPresenter.sign_up(output).model_dump(mode="json"))


@router.post("/login", status_code=status.HTTP_200_OK)
async def login(
    body: LoginRequest,
    use_case: Annotated[LoginUseCase, Depends(get_login_use_case)],
) -> dict:
    """Authenticate the caller and return a workspace-scoped token pair."""
    controller = LoginController(use_case)
    output = await controller.handle(
        email=body.email, password=body.password, workspace_id=body.workspace_id
    )
    return envelope(AuthPresenter.login(output).model_dump(mode="json"))


@router.post("/refresh", status_code=status.HTTP_200_OK)
async def refresh_tokens(
    body: RefreshRequest,
    use_case: Annotated[RefreshTokensUseCase, Depends(get_refresh_tokens_use_case)],
) -> dict:
    """Rotate the supplied refresh token, returning a brand-new pair."""
    controller = RefreshTokensController(use_case)
    output = await controller.handle(
        refresh_token=body.refresh_token, workspace_id=body.workspace_id
    )
    return envelope(AuthPresenter.refresh(output).model_dump(mode="json"))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    body: LogoutRequest,
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[LogoutUseCase, Depends(get_logout_use_case)],
) -> Response:
    """Revoke the supplied refresh token. Idempotent; always returns 204."""
    controller = LogoutController(use_case)
    await controller.handle(refresh_token=body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", status_code=status.HTTP_200_OK)
async def get_me(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[GetMeUseCase, Depends(get_get_me_use_case)],
) -> dict:
    """Return the profile of the authenticated caller."""
    controller = GetMeController(use_case)
    output = await controller.handle(user_id=current_user.user_id)
    return envelope(AuthPresenter.me(output).model_dump(mode="json"))
