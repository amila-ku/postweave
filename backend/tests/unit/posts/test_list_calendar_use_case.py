"""Unit tests for :class:`ListCalendarUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from modules.posts.entities.post import Post, PostStatus
from modules.posts.use_cases.list_calendar import (
    ListCalendarInput,
    ListCalendarUseCase,
)


def _scheduled(workspace_id, at_utc) -> Post:
    """Build a SCHEDULED post with one platform variant."""
    return Post(
        id=uuid4(),
        workspace_id=workspace_id,
        created_by=uuid4(),
        content={
            "twitter": {"text": "hello"},
            "_target_channel_ids": [str(uuid4())],
        },
        status=PostStatus.SCHEDULED,
        scheduled_at_utc=at_utc,
        user_timezone="America/New_York",
    )


async def test_list_calendar_returns_window() -> None:
    """The repo is queried with the window and items strip internal fields."""
    workspace_id = uuid4()
    repo = AsyncMock()
    use_case = ListCalendarUseCase(repo)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = datetime(2026, 2, 1, tzinfo=UTC)

    posts = [
        _scheduled(workspace_id, datetime(2026, 1, 5, tzinfo=UTC)),
        _scheduled(workspace_id, datetime(2026, 1, 20, tzinfo=UTC)),
    ]
    repo.list_calendar.return_value = posts

    output = await use_case.execute(
        ListCalendarInput(workspace_id=workspace_id, start=start, end=end)
    )

    repo.list_calendar.assert_awaited_once_with(workspace_id, start=start, end=end)
    assert len(output.items) == 2
    # Reserved internal key should not surface in the API content.
    assert all("_target_channel_ids" not in i.content for i in output.items)
    # ...but the target channels are exposed as a field.
    assert [i.target_channel_ids for i in output.items] == [
        [UUID(p.content["_target_channel_ids"][0])] for p in posts
    ]
    assert all(i.status == PostStatus.SCHEDULED for i in output.items)


async def test_list_calendar_rejects_naive_datetimes() -> None:
    """Naive ``start``/``end`` are rejected per ADR-008."""
    use_case = ListCalendarUseCase(AsyncMock())
    with pytest.raises(ValueError, match="UTC-aware"):
        await use_case.execute(
            ListCalendarInput(
                workspace_id=uuid4(),
                start=datetime(2026, 1, 1),
                end=datetime(2026, 1, 2, tzinfo=UTC),
            )
        )


async def test_list_calendar_rejects_inverted_window() -> None:
    """``end <= start`` is rejected."""
    use_case = ListCalendarUseCase(AsyncMock())
    start = datetime(2026, 1, 5, tzinfo=UTC)
    end = start - timedelta(days=1)
    with pytest.raises(ValueError, match="after start"):
        await use_case.execute(ListCalendarInput(workspace_id=uuid4(), start=start, end=end))
