"""ListCalendarUseCase — Layer 2.

Returns posts whose ``scheduled_at_utc`` falls inside a half-open
``[start, end)`` UTC window. Used by the calendar view to render a
month/week/day grid of upcoming and published posts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..entities.post import PostStatus
from ..entities.post_content import public_content, stored_target_channel_ids
from .ports import PostRepository


@dataclass
class ListCalendarInput:
    """Input DTO for :class:`ListCalendarUseCase`."""

    workspace_id: UUID
    start: datetime
    end: datetime


@dataclass
class CalendarItem:
    """Read-model projection of a post for the calendar grid."""

    post_id: UUID
    status: PostStatus
    scheduled_at_utc: datetime | None
    user_timezone: str | None
    content: dict
    target_channel_ids: list[UUID] = field(default_factory=list)


@dataclass
class ListCalendarOutput:
    """Output DTO returned by :class:`ListCalendarUseCase`."""

    items: list[CalendarItem] = field(default_factory=list)


class ListCalendarUseCase:
    """Return scheduled / published posts overlapping a UTC window."""

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: ListCalendarInput) -> ListCalendarOutput:
        """Return the calendar window.

        Raises:
            ValueError: If ``start``/``end`` are naive (per ADR-008) or if
                ``end <= start``.
        """
        if input_dto.start.tzinfo is None or input_dto.end.tzinfo is None:
            raise ValueError("start/end must be UTC-aware datetimes (ADR-008)")
        if input_dto.end <= input_dto.start:
            raise ValueError("end must be strictly after start")

        posts = await self._post_repo.list_calendar(
            input_dto.workspace_id, start=input_dto.start, end=input_dto.end
        )

        items = [
            CalendarItem(
                post_id=p.id,
                status=p.status,
                scheduled_at_utc=p.scheduled_at_utc,
                user_timezone=p.user_timezone,
                content=public_content(p.content),
                target_channel_ids=stored_target_channel_ids(p.content),
            )
            for p in posts
        ]
        return ListCalendarOutput(items=items)
