"""Presenters — Layer 3.

Translate use-case output DTOs into HTTP response schemas (Pydantic models).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ..use_cases.get_me import GetMeOutput
from ..use_cases.login import LoginOutput
from ..use_cases.refresh_tokens import RefreshTokensOutput
from ..use_cases.sign_up import SignUpOutput


class UserResponse(BaseModel):
    """HTTP response body for a single user."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str | None = None
    email_verified_at: datetime | None = None
    created_at: datetime | None = None


class MeResponse(UserResponse):
    """HTTP response body for ``GET /auth/me``."""

    default_workspace_id: UUID | None = None


class TokenPairResponse(BaseModel):
    """Access + refresh token pair returned alongside auth responses."""

    access_token: str
    refresh_token: str
    refresh_token_expires_at: datetime
    token_type: str = "Bearer"


class SignUpResponse(BaseModel):
    """HTTP response body for ``POST /auth/signup``."""

    user: UserResponse
    workspace_id: UUID
    tokens: TokenPairResponse


class LoginResponse(BaseModel):
    """HTTP response body for ``POST /auth/login``."""

    user: UserResponse
    workspace_id: UUID | None
    tokens: TokenPairResponse


class RefreshTokensResponse(BaseModel):
    """HTTP response body for ``POST /auth/refresh``."""

    workspace_id: UUID | None
    access_token: str
    refresh_token: str
    refresh_token_expires_at: datetime
    token_type: str = "Bearer"


class AuthPresenter:
    """Static helpers mapping output DTOs to response models."""

    @staticmethod
    def _user_response(
        user_id: UUID,
        email: str,
        full_name: str | None,
        email_verified_at: datetime | None,
        created_at: datetime | None,
    ) -> UserResponse:
        """Build a :class:`UserResponse` from raw fields."""
        return UserResponse(
            id=user_id,
            email=email,
            full_name=full_name,
            email_verified_at=email_verified_at,
            created_at=created_at,
        )

    @staticmethod
    def sign_up(output: SignUpOutput) -> SignUpResponse:
        """Translate :class:`SignUpOutput` to :class:`SignUpResponse`."""
        return SignUpResponse(
            user=AuthPresenter._user_response(
                user_id=output.user.id,
                email=output.user.email,
                full_name=output.user.full_name,
                email_verified_at=output.user.email_verified_at,
                created_at=output.user.created_at,
            ),
            workspace_id=output.workspace_id,
            tokens=TokenPairResponse(
                access_token=output.tokens.access_token,
                refresh_token=output.tokens.refresh_token,
                refresh_token_expires_at=output.tokens.refresh_token_expires_at,
            ),
        )

    @staticmethod
    def login(output: LoginOutput) -> LoginResponse:
        """Translate :class:`LoginOutput` to :class:`LoginResponse`."""
        return LoginResponse(
            user=AuthPresenter._user_response(
                user_id=output.user.id,
                email=output.user.email,
                full_name=output.user.full_name,
                email_verified_at=output.user.email_verified_at,
                created_at=output.user.created_at,
            ),
            workspace_id=output.workspace_id,
            tokens=TokenPairResponse(
                access_token=output.tokens.access_token,
                refresh_token=output.tokens.refresh_token,
                refresh_token_expires_at=output.tokens.refresh_token_expires_at,
            ),
        )

    @staticmethod
    def refresh(output: RefreshTokensOutput) -> RefreshTokensResponse:
        """Translate :class:`RefreshTokensOutput` to :class:`RefreshTokensResponse`."""
        return RefreshTokensResponse(
            workspace_id=output.workspace_id,
            access_token=output.tokens.access_token,
            refresh_token=output.tokens.refresh_token,
            refresh_token_expires_at=output.tokens.refresh_token_expires_at,
        )

    @staticmethod
    def me(output: GetMeOutput) -> MeResponse:
        """Translate :class:`GetMeOutput` to :class:`MeResponse`."""
        return MeResponse(
            id=output.user.id,
            email=output.user.email,
            full_name=output.user.full_name,
            email_verified_at=output.user.email_verified_at,
            created_at=output.user.created_at,
            default_workspace_id=output.default_workspace_id,
        )
