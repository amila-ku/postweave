"""Unit tests for :class:`PollDuePostsUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

from modules.posts.entities.post import Post, PostStatus
from modules.posts.entities.post_channel import PostChannel, PostChannelStatus
from modules.scheduler.use_cases.poll_due_posts import (
    PollDuePostsInput,
    PollDuePostsUseCase,
)


def _scheduled_post(at_utc: datetime) -> Post:
    """Build a SCHEDULED post ready to flip to PUBLISHING."""
    return Post(
        id=uuid4(),
        workspace_id=uuid4(),
        created_by=uuid4(),
        content={"twitter": {"text": "x"}},
        status=PostStatus.SCHEDULED,
        scheduled_at_utc=at_utc,
    )


def _pending_pc(post_id) -> PostChannel:
    """Build a PENDING fan-out row."""
    return PostChannel(
        id=uuid4(),
        post_id=post_id,
        channel_id=uuid4(),
        status=PostChannelStatus.PENDING,
    )


async def test_poll_due_marks_publishing_and_returns_post_channel_ids() -> None:
    """Each due post is marked PUBLISHING and its PENDING rows are returned."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    now = datetime.now(UTC)
    post = _scheduled_post(now - timedelta(seconds=1))
    pc_a = _pending_pc(post.id)
    pc_b = _pending_pc(post.id)
    post_repo.list_due.return_value = [post]
    pc_repo.list_by_post.return_value = [pc_a, pc_b]

    use_case = PollDuePostsUseCase(post_repo, pc_repo)
    output = await use_case.execute(PollDuePostsInput(now=now))

    assert set(output.post_channel_ids) == {pc_a.id, pc_b.id}
    saved_post = post_repo.save.await_args.args[0]
    assert saved_post.status == PostStatus.PUBLISHING


async def test_poll_due_skips_already_published_channels() -> None:
    """Channels already PUBLISHED are filtered out of the returned set."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    post = _scheduled_post(datetime.now(UTC) - timedelta(seconds=1))
    pending = _pending_pc(post.id)
    published = _pending_pc(post.id)
    published.status = PostChannelStatus.PUBLISHED
    post_repo.list_due.return_value = [post]
    pc_repo.list_by_post.return_value = [pending, published]

    use_case = PollDuePostsUseCase(post_repo, pc_repo)
    output = await use_case.execute(PollDuePostsInput())

    assert output.post_channel_ids == [pending.id]


async def test_poll_due_respects_next_retry_at() -> None:
    """Channels with ``next_retry_at`` in the future are skipped."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    now = datetime.now(UTC)
    post = _scheduled_post(now - timedelta(seconds=1))
    not_yet = _pending_pc(post.id)
    not_yet.next_retry_at = now + timedelta(minutes=5)
    ready = _pending_pc(post.id)
    ready.next_retry_at = now - timedelta(seconds=5)

    post_repo.list_due.return_value = [post]
    pc_repo.list_by_post.return_value = [not_yet, ready]

    use_case = PollDuePostsUseCase(post_repo, pc_repo)
    output = await use_case.execute(PollDuePostsInput(now=now))
    assert output.post_channel_ids == [ready.id]


async def test_poll_due_empty_when_no_posts() -> None:
    """No due posts -> empty output, no saves."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    post_repo.list_due.return_value = []

    use_case = PollDuePostsUseCase(post_repo, pc_repo)
    output = await use_case.execute(PollDuePostsInput())

    assert output.post_channel_ids == []
    post_repo.save.assert_not_awaited()
    pc_repo.list_by_post.assert_not_awaited()
