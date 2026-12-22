"""Unit tests for :class:`LoginUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from modules.auth.entities.exceptions import InvalidCredentialsError
from modules.auth.entities.user import User
from modules.auth.use_cases.login import LoginInput, LoginUseCase
from modules.auth.use_cases.ports import (
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
)


def _build_access(default: object = None) -> WorkspaceAccessPort:
    """Return a workspace-access port whose default workspace is configurable."""
    access = AsyncMock(spec=WorkspaceAccessPort)
    access.default_workspace_id.return_value = default
    return access


def _build_user(*, deleted: bool = False) -> User:
    """Return a representative active (or soft-deleted) user."""
    return User(
        id=uuid4(),
        email="dave@example.com",
        password_hash="bcrypt::hash",
        full_name="Dave",
        created_at=datetime.now(UTC),
        deleted_at=datetime.now(UTC) if deleted else None,
    )


def _build_hasher(verify_returns: bool = True) -> PasswordHasherPort:
    """Return a hasher whose ``verify`` returns a configurable boolean."""
    hasher = MagicMock(spec=PasswordHasherPort)
    hasher.hash.return_value = "irrelevant"
    hasher.verify.return_value = verify_returns
    return hasher


@pytest.mark.unit
async def test_login_happy_path_returns_user_and_token_pair() -> None:
    """Correct credentials yield a token pair and the active user."""
    user = _build_user()
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_email.return_value = user
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)

    with patch(
        "modules.auth.use_cases._token_service.create_token",
        return_value="fake.jwt",
    ):
        use_case = LoginUseCase(
            user_repo=user_repo,
            refresh_token_repo=refresh_repo,
            password_hasher=_build_hasher(verify_returns=True),
            workspace_access=_build_access(),
        )
        output = await use_case.execute(
            LoginInput(email="Dave@Example.com", password="hunter2hunter2")
        )

    assert output.user.id == user.id
    assert output.tokens.access_token == "fake.jwt"
    user_repo.get_by_email.assert_awaited_with("dave@example.com")
    refresh_repo.save.assert_awaited_once()


@pytest.mark.unit
async def test_login_rejects_unknown_email() -> None:
    """Missing user surfaces as :class:`InvalidCredentialsError` (no enumeration)."""
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_email.return_value = None
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)

    use_case = LoginUseCase(
        user_repo=user_repo,
        refresh_token_repo=refresh_repo,
        password_hasher=_build_hasher(verify_returns=True),
        workspace_access=_build_access(),
    )

    with pytest.raises(InvalidCredentialsError):
        await use_case.execute(LoginInput(email="ghost@example.com", password="hunter2hunter2"))
    refresh_repo.save.assert_not_awaited()


@pytest.mark.unit
async def test_login_rejects_bad_password() -> None:
    """Wrong password surfaces as :class:`InvalidCredentialsError`."""
    user = _build_user()
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_email.return_value = user
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)

    use_case = LoginUseCase(
        user_repo=user_repo,
        refresh_token_repo=refresh_repo,
        password_hasher=_build_hasher(verify_returns=False),
        workspace_access=_build_access(),
    )

    with pytest.raises(InvalidCredentialsError):
        await use_case.execute(LoginInput(email=user.email, password="wrong-password"))
    refresh_repo.save.assert_not_awaited()
