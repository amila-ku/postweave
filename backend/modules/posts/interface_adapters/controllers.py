"""Controllers — Layer 3.

Translate HTTP request payloads into use-case input DTOs, call the use case
and return its output DTO. Routers (Layer 4) call these and pass the result
to a presenter.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from ..use_cases.create_post import (
    CreatePostInput,
    CreatePostOutput,
    CreatePostUseCase,
)
from ..use_cases.delete_post import (
    DeletePostInput,
    DeletePostOutput,
    DeletePostUseCase,
)
from ..use_cases.get_post import (
    GetPostInput,
    GetPostOutput,
    GetPostUseCase,
)
from ..use_cases.list_calendar import (
    ListCalendarInput,
    ListCalendarOutput,
    ListCalendarUseCase,
)
from ..use_cases.list_queue import (
    ListQueueInput,
    ListQueueOutput,
    ListQueueUseCase,
)
from ..use_cases.schedule_post import (
    SchedulePostInput,
    SchedulePostOutput,
    SchedulePostUseCase,
    TikTokOptions,
)
from ..use_cases.unschedule_post import (
    UnschedulePostInput,
    UnschedulePostOutput,
    UnschedulePostUseCase,
)
from ..use_cases.update_post import (
    UpdatePostInput,
    UpdatePostOutput,
    UpdatePostUseCase,
)


class CreatePostController:
    """Bridge ``POST /posts`` to :class:`CreatePostUseCase`."""

    def __init__(self, use_case: CreatePostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        workspace_id: UUID,
        created_by: UUID,
        content: dict,
        target_channel_ids: list[UUID],
    ) -> CreatePostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            CreatePostInput(
                workspace_id=workspace_id,
                created_by=created_by,
                content=content,
                target_channel_ids=target_channel_ids,
            )
        )


class UpdatePostController:
    """Bridge ``PATCH /posts/{id}`` to :class:`UpdatePostUseCase`."""

    def __init__(self, use_case: UpdatePostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        post_id: UUID,
        content: dict | None,
        target_channel_ids: list[UUID] | None,
    ) -> UpdatePostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            UpdatePostInput(
                post_id=post_id,
                content=content,
                target_channel_ids=target_channel_ids,
            )
        )


class SchedulePostController:
    """Bridge ``POST /posts/{id}/schedule`` to :class:`SchedulePostUseCase`."""

    def __init__(self, use_case: SchedulePostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        post_id: UUID,
        scheduled_at_utc: datetime,
        user_timezone: str,
        target_channel_ids: list[UUID],
        tiktok_options: TikTokOptions | None,
        tiktok_channel_ids: list[UUID],
    ) -> SchedulePostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            SchedulePostInput(
                post_id=post_id,
                scheduled_at_utc=scheduled_at_utc,
                user_timezone=user_timezone,
                target_channel_ids=target_channel_ids,
                tiktok_options=tiktok_options,
                tiktok_channel_ids=tiktok_channel_ids,
            )
        )


class UnschedulePostController:
    """Bridge ``POST /posts/{id}/unschedule`` to :class:`UnschedulePostUseCase`."""

    def __init__(self, use_case: UnschedulePostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, post_id: UUID) -> UnschedulePostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(UnschedulePostInput(post_id=post_id))


class DeletePostController:
    """Bridge ``DELETE /posts/{id}`` to :class:`DeletePostUseCase`."""

    def __init__(self, use_case: DeletePostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, post_id: UUID) -> DeletePostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(DeletePostInput(post_id=post_id))


class GetPostController:
    """Bridge ``GET /posts/{id}`` to :class:`GetPostUseCase`."""

    def __init__(self, use_case: GetPostUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, post_id: UUID) -> GetPostOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(GetPostInput(post_id=post_id))


class ListCalendarController:
    """Bridge ``GET /posts/calendar`` to :class:`ListCalendarUseCase`."""

    def __init__(self, use_case: ListCalendarUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self, *, workspace_id: UUID, start: datetime, end: datetime
    ) -> ListCalendarOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            ListCalendarInput(workspace_id=workspace_id, start=start, end=end)
        )


class ListQueueController:
    """Bridge ``GET /posts/queue`` to :class:`ListQueueUseCase`."""

    def __init__(self, use_case: ListQueueUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self, *, workspace_id: UUID, after: datetime | None, limit: int
    ) -> ListQueueOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            ListQueueInput(workspace_id=workspace_id, after=after, limit=limit)
        )
