"""ListQueueUseCase — Layer 2.

Returns the next N upcoming scheduled posts for a workspace, ordered by
``scheduled_at_utc`` ascending.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from ..entities.post import PostStatus
from ..entities.post_content import public_content, stored_target_channel_ids
from .ports import PostRepository


@dataclass
class ListQueueInput:
    """Input DTO for :class:`ListQueueUseCase`."""

    workspace_id: UUID
    after: datetime | None = None
    limit: int = 20


@dataclass
class QueueItem:
    """Read-model projection of an upcoming post."""

    post_id: UUID
    status: PostStatus
    scheduled_at_utc: datetime
    user_timezone: str | None
    content: dict
    target_channel_ids: list[UUID] = field(default_factory=list)


@dataclass
class ListQueueOutput:
    """Output DTO returned by :class:`ListQueueUseCase`."""

    items: list[QueueItem] = field(default_factory=list)


class ListQueueUseCase:
    """Return the next ``limit`` scheduled posts strictly after ``after``."""

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: ListQueueInput) -> ListQueueOutput:
        """Return the queue page.

        Raises:
            ValueError: If ``limit`` is non-positive.
        """
        if input_dto.limit <= 0:
            raise ValueError("limit must be positive")

        after = input_dto.after or datetime.now(UTC)
        if after.tzinfo is None:
            raise ValueError("after must be UTC-aware (ADR-008)")

        posts = await self._post_repo.list_queue(
            input_dto.workspace_id, after=after, limit=input_dto.limit
        )

        items: list[QueueItem] = []
        for p in posts:
            if p.scheduled_at_utc is None:
                continue
            items.append(
                QueueItem(
                    post_id=p.id,
                    status=p.status,
                    scheduled_at_utc=p.scheduled_at_utc,
                    user_timezone=p.user_timezone,
                    content=public_content(p.content),
                    target_channel_ids=stored_target_channel_ids(p.content),
                )
            )
        return ListQueueOutput(items=items)
