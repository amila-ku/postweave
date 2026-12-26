"""Bridge adapter from compose → posts module — Layer 3.

This is the only compose file outside the DI wiring
(``frameworks/dependencies.py``) that imports from another module. It implements :class:`PostSchedulerPort` by calling the posts
module's use cases, so the rest of compose stays decoupled from
``modules.posts``. Posts errors (``DomainError`` subclasses with user-safe
``detail``) pass through unchanged.
"""

from __future__ import annotations

import asyncio
import functools
from uuid import UUID

from core.exceptions import ValidationError
from core.telemetry import get_logger
from modules.posts.entities.channel_targeting import TargetChannel
from modules.posts.use_cases.create_and_schedule_post import (
    CreateAndSchedulePostInput,
    CreateAndSchedulePostOutput,
    CreateAndSchedulePostUseCase,
)
from modules.posts.use_cases.get_posting_context import GetPostingContextUseCase

from ...use_cases.ports import (
    ChannelSummary,
    PostingContextSummary,
    PostSchedulerPort,
    SchedulePostBridgeInput,
    SchedulePostBridgeOutput,
)

logger = get_logger(__name__)

# Scheduling tasks still running after their caller went away (client
# disconnected). asyncio only keeps weak references to tasks.
_in_flight: set[asyncio.Task[CreateAndSchedulePostOutput]] = set()


def _log_orphaned_outcome(
    task: asyncio.Task[CreateAndSchedulePostOutput], *, workspace_id: str, user_id: str
) -> None:
    """Log how a scheduling task ended after its caller was cancelled."""
    log = logger.bind(workspace_id=workspace_id, user_id=user_id)
    if task.cancelled():
        log.warning("compose.bridge.orphaned_schedule_cancelled")
    elif (exc := task.exception()) is not None:
        log.warning("compose.bridge.orphaned_schedule_failed", error_type=type(exc).__name__)
    else:
        log.info("compose.bridge.orphaned_schedule_saved", post_id=str(task.result().post_id))


def _uuids(values: list[str], field: str) -> list[UUID]:
    """Parse ids sent by the model.

    Raises:
        ValidationError: Naming the field and the bad value.
    """
    parsed: list[UUID] = []
    for value in values:
        try:
            parsed.append(UUID(value))
        except ValueError as exc:
            raise ValidationError(f"{field} contains an invalid id: {value!r}.") from exc
    return parsed


def _summary(channel: TargetChannel) -> ChannelSummary:
    return ChannelSummary(
        id=str(channel.id),
        platform=channel.platform,
        name=channel.name,
        is_active=channel.is_active,
    )


class PostsModulePostSchedulerBridge(PostSchedulerPort):
    """Concrete bridge to the posts module.

    Args:
        create_and_schedule: Use case that creates and schedules atomically.
        posting_context: Use case returning a workspace's timezone and accounts.
    """

    def __init__(
        self,
        create_and_schedule: CreateAndSchedulePostUseCase,
        posting_context: GetPostingContextUseCase,
    ) -> None:
        """Wire the bridge with the posts use cases."""
        self._create_and_schedule = create_and_schedule
        self._posting_context = posting_context

    async def create_and_schedule(
        self, input_dto: SchedulePostBridgeInput
    ) -> SchedulePostBridgeOutput:
        """Create and schedule the post; finishes even if the client disconnects.

        The work runs in its own task behind :func:`asyncio.shield`: if the SSE
        stream is cancelled mid-call, the transaction and the idempotency
        record still complete, so a retry finds the post instead of making a
        second one.
        """
        use_case_input = CreateAndSchedulePostInput(
            workspace_id=input_dto.workspace_id,
            created_by=input_dto.user_id,
            platforms=list(input_dto.platforms),
            text=input_dto.content,
            scheduled_at=input_dto.scheduled_at,
            platform_overrides=dict(input_dto.platform_overrides),
            channel_ids=_uuids(input_dto.channel_ids, "channel_ids"),
            media_ids=_uuids(input_dto.media_asset_ids, "media_asset_ids"),
            idempotency_scope=input_dto.session_id,
            source="compose",
        )
        task = asyncio.ensure_future(self._create_and_schedule.execute(use_case_input))
        _in_flight.add(task)
        task.add_done_callback(_in_flight.discard)
        try:
            out = await asyncio.shield(task)
        except asyncio.CancelledError:
            # Nobody will see the outcome now; record it in the logs instead.
            task.add_done_callback(
                functools.partial(
                    _log_orphaned_outcome,
                    workspace_id=str(input_dto.workspace_id),
                    user_id=str(input_dto.user_id),
                )
            )
            raise
        return SchedulePostBridgeOutput(
            post_id=str(out.post_id),
            scheduled_at=out.scheduled_at_utc,
            user_timezone=out.user_timezone,
            platforms=list(out.platforms),
            channels=[_summary(c) for c in out.channels],
            already_existed=out.replayed,
        )

    async def get_posting_context(self, workspace_id: UUID) -> PostingContextSummary:
        """Return the workspace's timezone and accounts."""
        ctx = await self._posting_context.execute(workspace_id)
        return PostingContextSummary(
            timezone=ctx.timezone,
            channels=[_summary(c) for c in ctx.channels],
        )
