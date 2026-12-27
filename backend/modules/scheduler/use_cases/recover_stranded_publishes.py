"""RecoverStrandedPublishesUseCase — Layer 2.

The tick commits posts as PUBLISHING and then enqueues one publish job per
fan-out row. If enqueueing fails (Redis error) or the process dies between the
two, those rows stay PENDING under a PUBLISHING post, and the poller never sees
them again (it reads only SCHEDULED posts). This use case finds such rows, so
the scheduler (Layer 4) can enqueue them again.

Re-enqueueing is safe: jobs carry a deterministic id per
``(post_channel_id, scheduled_at)``, so a row whose job still exists is not
enqueued twice, and the publish use case is idempotent for PUBLISHED rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from modules.posts.use_cases.ports import PostChannelRepository

from .poll_due_posts import DuePostChannel

STRANDED_AFTER = timedelta(minutes=5)
"""How long a row may wait under a PUBLISHING post before it counts as lost."""


@dataclass
class RecoverStrandedPublishesInput:
    """Input DTO for :class:`RecoverStrandedPublishesUseCase`."""

    now: datetime | None = None
    limit: int = 100


@dataclass
class RecoverStrandedPublishesOutput:
    """Output DTO: the fan-out rows to enqueue again."""

    items: list[DuePostChannel] = field(default_factory=list)


class RecoverStrandedPublishesUseCase:
    """Find PENDING fan-out rows of PUBLISHING posts that no job owns."""

    def __init__(self, post_channel_repo: PostChannelRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_channel_repo = post_channel_repo

    async def execute(
        self, input_dto: RecoverStrandedPublishesInput
    ) -> RecoverStrandedPublishesOutput:
        """Return rows stuck for longer than :data:`STRANDED_AFTER`."""
        now = input_dto.now or datetime.now(UTC)
        rows = await self._post_channel_repo.list_stranded(
            stale_before=now - STRANDED_AFTER, limit=input_dto.limit
        )
        return RecoverStrandedPublishesOutput(
            items=[
                DuePostChannel(
                    post_id=row.post_id,
                    post_channel_id=row.id,
                    channel_id=row.channel_id,
                    scheduled_at_utc=row.scheduled_at_utc,
                )
                for row in rows
            ]
        )
