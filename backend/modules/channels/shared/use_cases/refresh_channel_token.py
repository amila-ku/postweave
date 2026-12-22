"""RefreshChannelTokenUseCase — Layer 2.

Implements ADR-007: load a channel, call ``ChannelOAuthPort.refresh()`` with
its refresh token, persist the new token pair. On failure, flip the channel
to :class:`ChannelStatus.NEEDS_RECONNECT` and save the reason.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from ..entities.channel import PROVIDER_MANAGED, Channel
from ..entities.exceptions import (
    ChannelNotFoundError,
    TokenRefreshFailedError,
)
from .ports import ChannelOAuthPort, ChannelRepository


@dataclass
class RefreshChannelTokenInput:
    """Input DTO for :class:`RefreshChannelTokenUseCase`."""

    channel_id: UUID


@dataclass
class RefreshChannelTokenOutput:
    """Output DTO returned by :class:`RefreshChannelTokenUseCase`."""

    channel_id: UUID
    refreshed: bool
    needs_reconnect: bool
    error: str | None = None
    expires_at: datetime | None = None


class RefreshChannelTokenUseCase:
    """Refresh one channel's OAuth tokens, flipping state on failure."""

    def __init__(
        self,
        channel_repo: ChannelRepository,
        oauth_port: ChannelOAuthPort,
    ) -> None:
        """Wire the use case with its repository and OAuth port."""
        self._channel_repo = channel_repo
        self._oauth_port = oauth_port

    async def execute(self, input_dto: RefreshChannelTokenInput) -> RefreshChannelTokenOutput:
        """Run the refresh.

        Raises:
            ChannelNotFoundError: ``channel_id`` doesn't exist.
        """
        channel: Channel | None = await self._channel_repo.get_by_id_including_deleted(
            input_dto.channel_id
        )
        if channel is None:
            raise ChannelNotFoundError(f"Channel {input_dto.channel_id} not found")

        # ADR-016: provider-managed channels hold no refresh token of their
        # own; the provider refreshes platform tokens. Their gateway's
        # ``refresh`` health-checks the provider account id instead.
        if channel.provider in PROVIDER_MANAGED:
            credential = channel.provider_account_id or ""
        else:
            credential = channel.refresh_token or ""

        if not credential:
            channel.mark_needs_reconnect("No refresh token on file")
            await self._channel_repo.save(channel)
            return RefreshChannelTokenOutput(
                channel_id=channel.id,
                refreshed=False,
                needs_reconnect=True,
                error="No refresh token on file",
            )

        try:
            tokens = await self._oauth_port.refresh(credential)
        except TokenRefreshFailedError as exc:
            channel.mark_needs_reconnect(str(exc.detail))
            await self._channel_repo.save(channel)
            return RefreshChannelTokenOutput(
                channel_id=channel.id,
                refreshed=False,
                needs_reconnect=True,
                error=str(exc.detail),
            )
        except Exception as exc:  # noqa: BLE001 — translate
            channel.mark_needs_reconnect(str(exc))
            await self._channel_repo.save(channel)
            return RefreshChannelTokenOutput(
                channel_id=channel.id,
                refreshed=False,
                needs_reconnect=True,
                error=str(exc),
            )

        channel.apply_refreshed_tokens(
            access=tokens.access_token,
            refresh=tokens.refresh_token,
            expires_at=tokens.expires_at,
        )
        channel.last_refresh_attempt_at = datetime.now(UTC)
        await self._channel_repo.save(channel)
        return RefreshChannelTokenOutput(
            channel_id=channel.id,
            refreshed=True,
            needs_reconnect=False,
            expires_at=tokens.expires_at,
        )
