"""PollDuePostsUseCase — Layer 2.

Periodically invoked by the scheduler tick (Layer 4) when this instance
holds the Redis leader lock (ADR-005). Finds posts whose
``scheduled_at_utc <= now`` and ``status = SCHEDULED``, atomically marks
each PUBLISHING via :class:`Post.mark_publishing`, and returns the list of
fan-out ``post_channel_id`` values to enqueue as ARQ jobs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from core.telemetry import get_logger
from modules.posts.entities.post import PostStatus
from modules.posts.entities.post_channel import PostChannelStatus
from modules.posts.use_cases.ports import PostChannelRepository, PostRepository

logger = get_logger(__name__)


@dataclass
class PollDuePostsInput:
    """Input DTO for :class:`PollDuePostsUseCase`."""

    now: datetime | None = None
    limit: int = 100


@dataclass
class DuePostChannel:
    """One fan-out row ready for an ARQ publish job."""

    post_id: UUID
    post_channel_id: UUID
    channel_id: UUID
    scheduled_at_utc: datetime | None = None


@dataclass
class PollDuePostsOutput:
    """Output DTO returned by :class:`PollDuePostsUseCase`."""

    post_channel_ids: list[UUID] = field(default_factory=list)
    items: list[DuePostChannel] = field(default_factory=list)


class PollDuePostsUseCase:
    """Find due posts, transition them PUBLISHING, and return their fan-out ids."""

    def __init__(
        self,
        post_repo: PostRepository,
        post_channel_repo: PostChannelRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._post_repo = post_repo
        self._post_channel_repo = post_channel_repo

    async def execute(self, input_dto: PollDuePostsInput) -> PollDuePostsOutput:
        """Return the set of post-channel ids that need a publish job.

        Idempotent — running the use case twice does not produce duplicate
        ids: the second call sees PUBLISHING posts and skips them.
        """
        now = input_dto.now or datetime.now(UTC)
        due = await self._post_repo.list_due(now=now, limit=input_dto.limit)

        items: list[DuePostChannel] = []
        for post in due:
            if post.status != PostStatus.SCHEDULED:
                continue
            try:
                post.mark_publishing()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "scheduler.poll.mark_publishing_failed",
                    post_id=str(post.id),
                    status=post.status.value,
                    error=str(exc),
                )
                continue
            await self._post_repo.save(post)

            channels = await self._post_channel_repo.list_by_post(post.id)
            for ch in channels:
                if ch.status in (
                    PostChannelStatus.PUBLISHED,
                    PostChannelStatus.PUBLISHING,
                ):
                    continue
                # Honour retry windows — skip rows that asked to be retried later.
                if ch.next_retry_at is not None and ch.next_retry_at > now:
                    continue
                items.append(
                    DuePostChannel(
                        post_id=post.id,
                        post_channel_id=ch.id,
                        channel_id=ch.channel_id,
                        scheduled_at_utc=ch.scheduled_at_utc,
                    )
                )

        return PollDuePostsOutput(
            post_channel_ids=[i.post_channel_id for i in items],
            items=items,
        )
