"""Unit tests for :class:`RefreshTokensUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from modules.auth.entities.exceptions import (
    RefreshTokenExpiredError,
    RefreshTokenRevokedError,
)
from modules.auth.entities.refresh_token import RefreshToken
from modules.auth.entities.user import User
from modules.auth.use_cases._token_service import hash_refresh_token
from modules.auth.use_cases.ports import (
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
)
from modules.auth.use_cases.refresh_tokens import (
    RefreshTokensInput,
    RefreshTokensUseCase,
)


def _build_user() -> User:
    """Return a representative active user."""
    return User(
        id=uuid4(),
        email="erin@example.com",
        password_hash="bcrypt::hash",
        full_name="Erin",
        created_at=datetime.now(UTC),
    )


def _build_active_record(user_id: UUID, raw: str) -> RefreshToken:
    """Build a refresh token record with the supplied raw value, still active."""
    return RefreshToken(
        id=uuid4(),
        user_id=user_id,
        token_hash=hash_refresh_token(raw),
        expires_at=datetime.now(UTC) + timedelta(days=1),
        revoked_at=None,
        created_at=datetime.now(UTC),
    )


@pytest.mark.unit
async def test_refresh_happy_path_rotates_token() -> None:
    """A valid refresh token is revoked and a fresh pair is issued."""
    user = _build_user()
    raw = "raw-refresh-token"
    record = _build_active_record(user.id, raw)

    refresh_repo = AsyncMock(spec=RefreshTokenRepository)
    refresh_repo.find_by_hash.return_value = record
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user

    with patch(
        "modules.auth.use_cases._token_service.create_token",
        return_value="fake.jwt",
    ):
        use_case = RefreshTokensUseCase(
            refresh_token_repo=refresh_repo,
            user_repo=user_repo,
            workspace_access=AsyncMock(spec=WorkspaceAccessPort),
        )
        output = await use_case.execute(RefreshTokensInput(refresh_token=raw))

    assert output.user_id == user.id
    assert output.tokens.access_token == "fake.jwt"
    refresh_repo.revoke.assert_awaited_once()
    refresh_repo.save.assert_awaited_once()  # new refresh row persisted


@pytest.mark.unit
async def test_refresh_rejects_unknown_token() -> None:
    """Unknown refresh tokens raise :class:`RefreshTokenRevokedError`."""
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)
    refresh_repo.find_by_hash.return_value = None
    user_repo = AsyncMock(spec=UserRepository)

    use_case = RefreshTokensUseCase(
        refresh_token_repo=refresh_repo,
        user_repo=user_repo,
        workspace_access=AsyncMock(spec=WorkspaceAccessPort),
    )

    with pytest.raises(RefreshTokenRevokedError):
        await use_case.execute(RefreshTokensInput(refresh_token="who-am-i"))
    refresh_repo.revoke.assert_not_awaited()
    refresh_repo.save.assert_not_awaited()


@pytest.mark.unit
async def test_refresh_rejects_expired_token() -> None:
    """Expired refresh tokens raise :class:`RefreshTokenExpiredError`."""
    user = _build_user()
    raw = "raw-refresh-token"
    expired_record = RefreshToken(
        id=uuid4(),
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
        revoked_at=None,
        created_at=datetime.now(UTC) - timedelta(days=8),
    )

    refresh_repo = AsyncMock(spec=RefreshTokenRepository)
    refresh_repo.find_by_hash.return_value = expired_record
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user

    use_case = RefreshTokensUseCase(
        refresh_token_repo=refresh_repo,
        user_repo=user_repo,
        workspace_access=AsyncMock(spec=WorkspaceAccessPort),
    )

    with pytest.raises(RefreshTokenExpiredError):
        await use_case.execute(RefreshTokensInput(refresh_token=raw))
    refresh_repo.revoke.assert_not_awaited()
    refresh_repo.save.assert_not_awaited()
