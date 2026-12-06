"""DisconnectChannelUseCase — Layer 2.

Soft-disconnects a channel and best-effort revokes the access token on the
platform's revocation endpoint. The platform-specific revocation is delegated
to a :class:`ChannelOAuthPort` resolved by the caller (so we don't pull a
gateway dispatcher into Layer 2).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.channel import Channel
from ..entities.exceptions import (
    AuthorizationError,
    ChannelNotFoundError,
)
from .ports import ChannelOAuthPort, ChannelRepository

# Re-export the core import to keep imports tidy at use_case level.
__all__ = [
    "AuthorizationError",
    "DisconnectChannelInput",
    "DisconnectChannelOutput",
    "DisconnectChannelUseCase",
]


@dataclass
class DisconnectChannelInput:
    """Input DTO for :class:`DisconnectChannelUseCase`."""

    channel_id: UUID
    workspace_id: UUID


@dataclass
class DisconnectChannelOutput:
    """Output DTO returned by :class:`DisconnectChannelUseCase`."""

    channel_id: UUID
    revoked: bool


class DisconnectChannelUseCase:
    """Soft-delete a channel and (best-effort) revoke its token upstream.

    Token revocation failures are swallowed — losing access to revoke is
    not a reason to leave the channel connected on our side.
    """

    def __init__(
        self,
        channel_repo: ChannelRepository,
        oauth_port: ChannelOAuthPort,
    ) -> None:
        """Wire the use case with its repository and (per-platform) OAuth port."""
        self._channel_repo = channel_repo
        self._oauth_port = oauth_port

    async def execute(self, input_dto: DisconnectChannelInput) -> DisconnectChannelOutput:
        """Disconnect the channel; return whether revocation succeeded."""
        channel: Channel | None = await self._channel_repo.get_by_id(input_dto.channel_id)
        if channel is None:
            raise ChannelNotFoundError(f"Channel {input_dto.channel_id} not found")
        if channel.workspace_id != input_dto.workspace_id:
            raise AuthorizationError(
                f"Channel {input_dto.channel_id} does not belong to workspace "
                f"{input_dto.workspace_id}"
            )

        revoked = False
        try:
            await self._oauth_port.revoke(channel.access_token)
            revoked = True
        except Exception:  # noqa: BLE001 — best-effort; do not bubble
            revoked = False

        channel.mark_disconnected()
        await self._channel_repo.save(channel)
        return DisconnectChannelOutput(channel_id=channel.id, revoked=revoked)
