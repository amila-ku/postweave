"""Unit tests for :class:`RefreshChannelTokenUseCase`.

All ports mocked with :class:`AsyncMock`. The use case must:

* Reload the channel including soft-deleted rows.
* Flip status to ``NEEDS_RECONNECT`` and persist when refresh fails.
* Apply refreshed tokens via :meth:`Channel.apply_refreshed_tokens` on success.
* Raise :class:`ChannelNotFoundError` when the channel is missing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.channels.shared.entities.channel import Channel, ChannelStatus
from modules.channels.shared.entities.exceptions import (
    ChannelNotFoundError,
    TokenRefreshFailedError,
)
from modules.channels.shared.use_cases.ports import OAuthTokens
from modules.channels.shared.use_cases.refresh_channel_token import (
    RefreshChannelTokenInput,
    RefreshChannelTokenUseCase,
)


def _channel(*, refresh_token: str | None = "rtok") -> Channel:
    """Build a sample :class:`Channel` for the tests."""
    return Channel(
        id=uuid4(),
        workspace_id=uuid4(),
        platform="twitter",
        external_account_id="acct",
        access_token="atok",
        refresh_token=refresh_token,
        token_expires_at=datetime.now(UTC) + timedelta(days=1),
        status=ChannelStatus.ACTIVE,
    )


@pytest.mark.asyncio
async def test_refresh_success_updates_tokens_and_persists() -> None:
    """On success, the entity is updated and saved through the repository."""
    channel = _channel()
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=channel)
    channel_repo.save = AsyncMock()

    new_expiry = datetime.now(UTC) + timedelta(hours=2)
    oauth_port = AsyncMock()
    oauth_port.refresh = AsyncMock(
        return_value=OAuthTokens(
            access_token="new-access",
            refresh_token="new-refresh",
            expires_at=new_expiry,
            scopes=["tweet.write"],
            external_account_id="acct",
        )
    )

    use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
    out = await use_case.execute(RefreshChannelTokenInput(channel_id=channel.id))

    assert out.refreshed is True
    assert out.needs_reconnect is False
    assert out.expires_at == new_expiry
    assert channel.access_token == "new-access"
    assert channel.refresh_token == "new-refresh"
    assert channel.status == ChannelStatus.ACTIVE
    channel_repo.save.assert_awaited_once_with(channel)


@pytest.mark.asyncio
async def test_refresh_failure_marks_needs_reconnect() -> None:
    """A failing provider call flips the channel to ``NEEDS_RECONNECT``."""
    channel = _channel()
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=channel)
    channel_repo.save = AsyncMock()
    oauth_port = AsyncMock()
    oauth_port.refresh = AsyncMock(side_effect=TokenRefreshFailedError("Twitter says no"))

    use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
    out = await use_case.execute(RefreshChannelTokenInput(channel_id=channel.id))

    assert out.refreshed is False
    assert out.needs_reconnect is True
    assert out.error == "Twitter says no"
    assert channel.status == ChannelStatus.NEEDS_RECONNECT
    assert channel.last_refresh_error == "Twitter says no"
    channel_repo.save.assert_awaited_once_with(channel)


@pytest.mark.asyncio
async def test_refresh_unexpected_exception_marks_needs_reconnect() -> None:
    """Non-domain exceptions are translated and persisted."""
    channel = _channel()
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=channel)
    channel_repo.save = AsyncMock()
    oauth_port = AsyncMock()
    oauth_port.refresh = AsyncMock(side_effect=RuntimeError("network down"))

    use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
    out = await use_case.execute(RefreshChannelTokenInput(channel_id=channel.id))

    assert out.needs_reconnect is True
    assert out.error == "network down"
    assert channel.status == ChannelStatus.NEEDS_RECONNECT


@pytest.mark.asyncio
async def test_refresh_without_refresh_token_marks_needs_reconnect() -> None:
    """Channels without a refresh token cannot be refreshed and need reconnect."""
    channel = _channel(refresh_token=None)
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=channel)
    channel_repo.save = AsyncMock()
    oauth_port = AsyncMock()

    use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
    out = await use_case.execute(RefreshChannelTokenInput(channel_id=channel.id))

    assert out.refreshed is False
    assert out.needs_reconnect is True
    oauth_port.refresh.assert_not_called()
    assert channel.status == ChannelStatus.NEEDS_RECONNECT


@pytest.mark.asyncio
async def test_refresh_raises_when_channel_missing() -> None:
    """A missing channel must raise :class:`ChannelNotFoundError`."""
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=None)
    oauth_port = AsyncMock()

    use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
    with pytest.raises(ChannelNotFoundError):
        await use_case.execute(RefreshChannelTokenInput(channel_id=uuid4()))


@pytest.mark.asyncio
async def test_provider_channel_refresh_health_checks_account_id() -> None:
    """ADR-016: a Post for Me channel passes its account id, not a refresh token."""
    channel = Channel(
        id=uuid4(),
        workspace_id=uuid4(),
        platform="instagram",
        external_account_id="1784",
        access_token="spc_1",
        refresh_token=None,
        provider="postforme",
        provider_account_id="spc_1",
    )
    channel_repo = AsyncMock()
    channel_repo.get_by_id_including_deleted = AsyncMock(return_value=channel)
    oauth_port = AsyncMock()
    oauth_port.refresh = AsyncMock(
        return_value=OAuthTokens(access_token="spc_1", refresh_token=None, expires_at=None)
    )

    out = await RefreshChannelTokenUseCase(channel_repo, oauth_port).execute(
        RefreshChannelTokenInput(channel_id=channel.id)
    )

    oauth_port.refresh.assert_awaited_once_with("spc_1")
    assert out.refreshed is True
    assert channel.status == ChannelStatus.ACTIVE
    assert channel.token_expires_at is None
