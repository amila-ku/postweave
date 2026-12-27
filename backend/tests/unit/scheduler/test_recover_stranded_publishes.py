"""Unit tests for :class:`RecoverStrandedPublishesUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

from modules.posts.entities.post_channel import PostChannel
from modules.scheduler.use_cases.recover_stranded_publishes import (
    STRANDED_AFTER,
    RecoverStrandedPublishesInput,
    RecoverStrandedPublishesUseCase,
)


async def test_returns_stranded_rows_older_than_the_threshold() -> None:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    row = PostChannel(id=uuid4(), post_id=uuid4(), channel_id=uuid4(), scheduled_at_utc=now)
    repo = AsyncMock()
    repo.list_stranded.return_value = [row]

    out = await RecoverStrandedPublishesUseCase(repo).execute(
        RecoverStrandedPublishesInput(now=now, limit=10)
    )

    repo.list_stranded.assert_awaited_once_with(stale_before=now - STRANDED_AFTER, limit=10)
    assert [(i.post_channel_id, i.scheduled_at_utc) for i in out.items] == [(row.id, now)]
