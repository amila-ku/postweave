"""ListChannelsUseCase — Layer 2.

Returns all non-deleted channels in the caller's workspace.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.channel import Channel
from .ports import ChannelRepository


@dataclass
class ListChannelsInput:
    """Input DTO for :class:`ListChannelsUseCase`."""

    workspace_id: UUID


@dataclass
class ListChannelsOutput:
    """Output DTO returned by :class:`ListChannelsUseCase`."""

    channels: list[Channel]


class ListChannelsUseCase:
    """List channels for a workspace."""

    def __init__(self, channel_repo: ChannelRepository) -> None:
        """Wire the use case with its repository."""
        self._channel_repo = channel_repo

    async def execute(self, input_dto: ListChannelsInput) -> ListChannelsOutput:
        """Return the workspace's active channels."""
        channels = await self._channel_repo.list_for_workspace(input_dto.workspace_id)
        return ListChannelsOutput(channels=channels)
