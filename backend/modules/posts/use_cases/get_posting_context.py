"""GetPostingContextUseCase — Layer 2.

Read-only: what a workspace can post to right now (its accounts and
timezone). The compose agent shows this to the model each turn so it can
pick accounts and convert local times correctly.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from core.telemetry import get_tracer

from ..entities.channel_targeting import TargetChannel
from .ports import PostingUnitOfWork

_tracer = get_tracer(__name__)


@dataclass
class PostingContext:
    """A workspace's timezone and connected accounts."""

    timezone: str
    channels: list[TargetChannel]


class GetPostingContextUseCase:
    """Return a workspace's posting context."""

    def __init__(self, uow: PostingUnitOfWork) -> None:
        """Wire the use case with its transaction factory."""
        self._uow = uow

    async def execute(self, workspace_id: UUID) -> PostingContext:
        """Read the workspace's timezone and channels in one transaction."""
        with _tracer.start_as_current_span("posts.get_posting_context") as span:
            span.set_attribute("workspace_id", str(workspace_id))
            async with self._uow.begin() as tx:
                timezone = await tx.workspace.get_timezone(workspace_id)
                channels = await tx.channels.list_for_workspace(workspace_id)
            span.set_attribute("channel_count", len(channels))
        return PostingContext(timezone=timezone, channels=channels)
