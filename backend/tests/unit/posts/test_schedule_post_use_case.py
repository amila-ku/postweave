"""Unit tests for :class:`SchedulePostUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.posts.entities.exceptions import (
    NoChannelsSelectedError,
    PostNotDraftError,
    PostNotFoundError,
    ScheduledTimeInPastError,
)
from modules.posts.entities.post import Post, PostStatus
from modules.posts.use_cases.schedule_post import (
    SchedulePostInput,
    SchedulePostUseCase,
    TikTokOptions,
)


def _draft(workspace_id=None, channel_ids=None) -> Post:
    """Build a DRAFT post with one platform variant populated."""
    return Post(
        id=uuid4(),
        workspace_id=workspace_id or uuid4(),
        created_by=uuid4(),
        content={
            "twitter": {"text": "hello"},
            "_target_channel_ids": [str(c) for c in (channel_ids or [])],
        },
        status=PostStatus.DRAFT,
    )


def _make_use_case() -> tuple[SchedulePostUseCase, AsyncMock, AsyncMock]:
    """Build a use case with AsyncMock ports."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    return SchedulePostUseCase(post_repo, pc_repo), post_repo, pc_repo


async def test_schedule_post_happy_path() -> None:
    """DRAFT -> SCHEDULED creates one PENDING PostChannel per target."""
    channel_a = uuid4()
    channel_b = uuid4()
    post = _draft(channel_ids=[channel_a, channel_b])
    use_case, post_repo, pc_repo = _make_use_case()
    post_repo.get_by_id.return_value = post

    when = datetime.now(UTC) + timedelta(hours=1)
    output = await use_case.execute(
        SchedulePostInput(
            post_id=post.id,
            scheduled_at_utc=when,
            user_timezone="America/New_York",
            target_channel_ids=[channel_a, channel_b],
        )
    )

    assert output.status == PostStatus.SCHEDULED
    assert output.scheduled_at_utc == when
    assert output.user_timezone == "America/New_York"
    assert len(output.post_channel_ids) == 2
    pc_repo.save_many.assert_awaited_once()
    saved = pc_repo.save_many.await_args.args[0]
    assert {pc.channel_id for pc in saved} == {channel_a, channel_b}
    assert all(pc.scheduled_at_utc == when for pc in saved)


async def test_schedule_post_applies_tiktok_options_only_to_tiktok_channels() -> None:
    """TikTok fields propagate only to channels listed in ``tiktok_channel_ids``."""
    tiktok_channel = uuid4()
    other_channel = uuid4()
    post = _draft()
    use_case, post_repo, pc_repo = _make_use_case()
    post_repo.get_by_id.return_value = post

    when = datetime.now(UTC) + timedelta(hours=1)
    await use_case.execute(
        SchedulePostInput(
            post_id=post.id,
            scheduled_at_utc=when,
            user_timezone="UTC",
            target_channel_ids=[tiktok_channel, other_channel],
            tiktok_channel_ids=[tiktok_channel],
            tiktok_options=TikTokOptions(
                disclosure_type="PAID_PARTNERSHIP",
                allow_comment=False,
                allow_duet=True,
                allow_stitch=False,
            ),
        )
    )
    saved = pc_repo.save_many.await_args.args[0]
    by_channel = {pc.channel_id: pc for pc in saved}
    assert by_channel[tiktok_channel].tiktok_disclosure_type == "PAID_PARTNERSHIP"
    assert by_channel[tiktok_channel].tiktok_allow_comment is False
    assert by_channel[other_channel].tiktok_disclosure_type is None
    assert by_channel[other_channel].tiktok_allow_comment is None


async def test_schedule_post_not_found() -> None:
    """A missing post raises :class:`PostNotFoundError`."""
    use_case, post_repo, _ = _make_use_case()
    post_repo.get_by_id.return_value = None
    with pytest.raises(PostNotFoundError):
        await use_case.execute(
            SchedulePostInput(
                post_id=uuid4(),
                scheduled_at_utc=datetime.now(UTC) + timedelta(hours=1),
                user_timezone="UTC",
                target_channel_ids=[uuid4()],
            )
        )


async def test_schedule_post_rejects_non_draft() -> None:
    """A post already SCHEDULED rejects the request via :class:`Post.schedule`."""
    channel_a = uuid4()
    post = _draft(channel_ids=[channel_a])
    post.status = PostStatus.SCHEDULED
    use_case, post_repo, _ = _make_use_case()
    post_repo.get_by_id.return_value = post
    with pytest.raises(PostNotDraftError):
        await use_case.execute(
            SchedulePostInput(
                post_id=post.id,
                scheduled_at_utc=datetime.now(UTC) + timedelta(hours=1),
                user_timezone="UTC",
                target_channel_ids=[channel_a],
            )
        )


async def test_schedule_post_rejects_past_time() -> None:
    """A past UTC time raises :class:`ScheduledTimeInPastError`."""
    channel_a = uuid4()
    post = _draft(channel_ids=[channel_a])
    use_case, post_repo, _ = _make_use_case()
    post_repo.get_by_id.return_value = post
    past = datetime.now(UTC) - timedelta(minutes=1)
    with pytest.raises(ScheduledTimeInPastError):
        await use_case.execute(
            SchedulePostInput(
                post_id=post.id,
                scheduled_at_utc=past,
                user_timezone="UTC",
                target_channel_ids=[channel_a],
            )
        )


async def test_schedule_post_rejects_no_channels() -> None:
    """Calling schedule with no targets and no stored targets is rejected."""
    post = _draft()  # no stored channel ids
    use_case, post_repo, _ = _make_use_case()
    post_repo.get_by_id.return_value = post
    with pytest.raises(NoChannelsSelectedError):
        await use_case.execute(
            SchedulePostInput(
                post_id=post.id,
                scheduled_at_utc=datetime.now(UTC) + timedelta(hours=1),
                user_timezone="UTC",
                target_channel_ids=[],
            )
        )
