"""Unit tests for :class:`CompleteOAuthUseCase`.

Mocks every port with :class:`AsyncMock` — no IO.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.channels.shared.entities.channel import Channel, ChannelStatus
from modules.channels.shared.entities.exceptions import (
    OAuthCallbackError,
    OAuthStateInvalidError,
)
from modules.channels.shared.entities.oauth_state import OAuthState
from modules.channels.shared.use_cases.complete_oauth import (
    CompleteOAuthInput,
    CompleteOAuthUseCase,
)
from modules.channels.shared.use_cases.ports import OAuthTokens


def _state_row(
    *, platform: str = "twitter", consumed: bool = False, expired: bool = False
) -> OAuthState:
    """Build an :class:`OAuthState` row for a mock state repo."""
    now = datetime.now(UTC)
    expires_at = now - timedelta(minutes=1) if expired else now + timedelta(minutes=5)
    return OAuthState(
        id=uuid4(),
        user_id=uuid4(),
        workspace_id=uuid4(),
        platform=platform,  # type: ignore[arg-type]
        state="STATE",
        code_verifier="verifier",
        consumed=consumed,
        expires_at=expires_at,
        created_at=now,
    )


def _tokens(*, external_account_id: str = "external-1") -> OAuthTokens:
    """Build a canonical :class:`OAuthTokens` bundle."""
    return OAuthTokens(
        access_token="access",
        refresh_token="refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        scopes=["tweet.read"],
        external_account_id=external_account_id,
        display_name="Alice",
        avatar_url="https://example/avatar.png",
    )


@pytest.mark.asyncio
async def test_complete_oauth_new_channel_inserts_and_consumes_state() -> None:
    """Happy path: provider returns tokens, we upsert a new channel and consume state."""
    state_row = _state_row()
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=state_row)
    state_repo.mark_consumed = AsyncMock()

    channel_repo = AsyncMock()
    channel_repo.find_by_workspace_platform_external = AsyncMock(return_value=None)
    channel_repo.save = AsyncMock()

    oauth_port = AsyncMock()
    oauth_port.exchange_code = AsyncMock(return_value=_tokens())

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=channel_repo, oauth_port=oauth_port
    )
    out = await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))

    assert out.platform == "twitter"
    assert out.external_account_id == "external-1"
    channel_repo.save.assert_awaited_once()
    saved: Channel = channel_repo.save.await_args.args[0]
    assert saved.access_token == "access"
    assert saved.refresh_token == "refresh"
    assert saved.status == ChannelStatus.ACTIVE
    state_repo.mark_consumed.assert_awaited_once_with(state_row.id)


@pytest.mark.asyncio
async def test_complete_oauth_existing_channel_is_revived() -> None:
    """If a soft-deleted channel exists we revive it instead of duplicating."""
    state_row = _state_row()
    existing = Channel(
        id=uuid4(),
        workspace_id=state_row.workspace_id,
        platform="twitter",
        external_account_id="external-1",
        access_token="old-token",
        deleted_at=datetime.now(UTC) - timedelta(days=1),
        status=ChannelStatus.DISCONNECTED,
    )

    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=state_row)
    state_repo.mark_consumed = AsyncMock()

    channel_repo = AsyncMock()
    channel_repo.find_by_workspace_platform_external = AsyncMock(return_value=existing)
    channel_repo.save = AsyncMock()

    oauth_port = AsyncMock()
    oauth_port.exchange_code = AsyncMock(return_value=_tokens())

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=channel_repo, oauth_port=oauth_port
    )
    out = await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))

    assert out.channel_id == existing.id
    saved: Channel = channel_repo.save.await_args.args[0]
    assert saved.access_token == "access"
    assert saved.deleted_at is None
    assert saved.status == ChannelStatus.ACTIVE


@pytest.mark.asyncio
async def test_complete_oauth_rejects_unknown_state() -> None:
    """An unknown state must raise :class:`OAuthStateInvalidError`."""
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=None)

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=AsyncMock()
    )
    with pytest.raises(OAuthStateInvalidError):
        await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="MISSING"))


@pytest.mark.asyncio
async def test_complete_oauth_rejects_expired_state() -> None:
    """An expired state row must raise :class:`OAuthStateInvalidError`."""
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=_state_row(expired=True))

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=AsyncMock()
    )
    with pytest.raises(OAuthStateInvalidError):
        await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))


@pytest.mark.asyncio
async def test_complete_oauth_rejects_consumed_state() -> None:
    """A previously-consumed state must not be re-usable."""
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=_state_row(consumed=True))

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=AsyncMock()
    )
    with pytest.raises(OAuthStateInvalidError):
        await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))


@pytest.mark.asyncio
async def test_complete_oauth_rejects_platform_mismatch() -> None:
    """A state for platform A must not be redeemable on platform B."""
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=_state_row(platform="twitter"))

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=AsyncMock()
    )
    with pytest.raises(OAuthStateInvalidError):
        await use_case.execute(CompleteOAuthInput(platform="facebook", code="abc", state="STATE"))


@pytest.mark.asyncio
async def test_complete_oauth_provider_error_becomes_oauth_callback_error() -> None:
    """A provider exception during exchange surfaces as :class:`OAuthCallbackError`."""
    state_row = _state_row()
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=state_row)
    oauth_port = AsyncMock()
    oauth_port.exchange_code = AsyncMock(side_effect=RuntimeError("boom"))

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=oauth_port
    )
    with pytest.raises(OAuthCallbackError):
        await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))


@pytest.mark.asyncio
async def test_complete_oauth_requires_external_account_id() -> None:
    """A token bundle without ``external_account_id`` must fail with OAuthCallbackError."""
    state_row = _state_row()
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=state_row)
    oauth_port = AsyncMock()
    oauth_port.exchange_code = AsyncMock(return_value=_tokens(external_account_id=""))

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=AsyncMock(), oauth_port=oauth_port
    )
    with pytest.raises(OAuthCallbackError):
        await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))


@pytest.mark.asyncio
async def test_direct_oauth_takes_over_a_provider_managed_channel() -> None:
    """ADR-016 migration path: direct OAuth re-points a Post for Me row to direct."""
    state_row = _state_row()
    existing = Channel(
        id=uuid4(),
        workspace_id=state_row.workspace_id,
        platform="twitter",
        external_account_id="external-1",
        access_token="spc_1",
        provider="postforme",
        provider_account_id="spc_1",
    )
    state_repo = AsyncMock()
    state_repo.get_by_state = AsyncMock(return_value=state_row)
    channel_repo = AsyncMock()
    channel_repo.find_by_workspace_platform_external = AsyncMock(return_value=existing)
    oauth_port = AsyncMock()
    oauth_port.exchange_code = AsyncMock(return_value=_tokens())

    use_case = CompleteOAuthUseCase(
        state_repo=state_repo, channel_repo=channel_repo, oauth_port=oauth_port
    )
    out = await use_case.execute(CompleteOAuthInput(platform="twitter", code="abc", state="STATE"))

    assert out.channel_id == existing.id
    assert existing.provider == "direct"
    assert existing.provider_account_id is None
    assert existing.access_token == "access"
