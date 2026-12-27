"""Unit tests for :class:`PublishPostChannelUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

from modules.posts.entities.post import Post, PostStatus
from modules.posts.entities.post_channel import PostChannel, PostChannelStatus
from modules.scheduler.use_cases.ports import ChannelRoute, PublishResult
from modules.scheduler.use_cases.publish_post_channel import (
    MAX_PUBLISH_ATTEMPTS,
    PublishPostChannelInput,
    PublishPostChannelUseCase,
)


def _post_channel() -> PostChannel:
    """Build a PENDING post-channel row."""
    return PostChannel(
        id=uuid4(),
        post_id=uuid4(),
        channel_id=uuid4(),
        status=PostChannelStatus.PENDING,
        scheduled_at_utc=datetime.now(UTC) + timedelta(minutes=5),
        attempt_count=0,
    )


def _publishing_post(post_id) -> Post:
    """Build a PUBLISHING post entity for tests."""
    return Post(
        id=post_id,
        workspace_id=uuid4(),
        created_by=uuid4(),
        content={"twitter": {"text": "hi"}},
        status=PostStatus.PUBLISHING,
    )


def _wire(
    *,
    post_channel: PostChannel | None,
    platform: str | None,
    result: PublishResult | None = None,
    raise_exc: Exception | None = None,
    provider: str = "direct",
) -> tuple[
    PublishPostChannelUseCase,
    AsyncMock,
    AsyncMock,
    AsyncMock,
    AsyncMock,
    AsyncMock,
]:
    """Wire a use case with five mocks for the three ports + factory + publisher."""
    post_repo = AsyncMock()
    pc_repo = AsyncMock()
    factory = AsyncMock()
    lookup = AsyncMock()
    publisher = AsyncMock()

    pc_repo.get_by_id.return_value = post_channel
    if post_channel is not None:
        pc_repo.list_by_post.return_value = [post_channel]
        post_repo.get_by_id.return_value = _publishing_post(post_channel.post_id)
    lookup.get_platform.return_value = platform
    lookup.get_route.return_value = (
        ChannelRoute(platform=platform, provider=provider) if platform is not None else None
    )

    factory.calls = []

    def _get(p: str, *, provider: str = "direct") -> AsyncMock:
        """Sync factory method: record the requested route, return the publisher."""
        factory.calls.append((p, provider))
        return publisher

    factory.get = _get
    if raise_exc is not None:
        publisher.publish_post_channel.side_effect = raise_exc
    else:
        publisher.publish_post_channel.return_value = result

    use_case = PublishPostChannelUseCase(post_repo, pc_repo, factory, lookup)
    return use_case, post_repo, pc_repo, factory, lookup, publisher


async def test_publish_success_marks_published_and_finalises_post() -> None:
    """A successful PublishResult transitions the row to PUBLISHED."""
    pc = _post_channel()
    use_case, post_repo, pc_repo, *_ = _wire(
        post_channel=pc,
        platform="twitter",
        result=PublishResult(
            success=True,
            platform_post_id="tw-1",
            platform_url="https://t.example/1",
        ),
    )

    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))

    assert output.success is True
    assert output.status == PostChannelStatus.PUBLISHED
    # Two saves: the in-flight mark_attempt, then mark_published.
    assert pc_repo.save.await_count >= 2
    # Parent post should have been re-saved as PUBLISHED.
    final_post_save = post_repo.save.await_args.args[0]
    assert final_post_save.status == PostStatus.PUBLISHED


async def test_publish_transient_failure_schedules_a_retry() -> None:
    """A retry_after hint before the last attempt puts the row back to PENDING."""
    pc = _post_channel()
    use_case, post_repo, pc_repo, *_ = _wire(
        post_channel=pc,
        platform="twitter",
        result=PublishResult(success=False, error="429 rate limited", retry_after=30),
    )

    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id, attempt=1))

    assert output.success is False
    assert output.will_retry is True
    assert output.retry_after == 30
    last_saved = pc_repo.save.await_args.args[0]
    assert last_saved.status == PostChannelStatus.PENDING
    assert last_saved.next_retry_at is not None
    assert last_saved.next_retry_at > datetime.now(UTC)
    assert last_saved.last_error == "429 rate limited"
    # The parent post stays PUBLISHING while a retry is due.
    post_repo.save.assert_not_awaited()


async def test_publish_transient_failure_on_the_last_attempt_is_terminal() -> None:
    """After MAX_PUBLISH_ATTEMPTS a retryable failure fails the row and the post."""
    pc = _post_channel()
    use_case, post_repo, pc_repo, *_ = _wire(
        post_channel=pc,
        platform="twitter",
        result=PublishResult(success=False, error="429 rate limited", retry_after=30),
    )

    output = await use_case.execute(
        PublishPostChannelInput(post_channel_id=pc.id, attempt=MAX_PUBLISH_ATTEMPTS)
    )

    assert output.will_retry is False
    last_saved = pc_repo.save.await_args.args[0]
    assert last_saved.status == PostChannelStatus.FAILED
    assert last_saved.next_retry_at is None
    assert post_repo.save.await_args.args[0].status == PostStatus.FAILED


async def test_publish_permanent_failure_marks_failed_without_retry() -> None:
    """A failure with no retry_after hint marks FAILED with ``next_retry_at`` = None."""
    pc = _post_channel()
    use_case, _, pc_repo, *_ = _wire(
        post_channel=pc,
        platform="twitter",
        result=PublishResult(success=False, error="invalid token", retry_after=None),
    )

    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))

    assert output.success is False
    assert output.retry_after is None
    last_saved = pc_repo.save.await_args.args[0]
    assert last_saved.status == PostChannelStatus.FAILED
    assert last_saved.next_retry_at is None


async def test_publish_unexpected_exception_is_terminal() -> None:
    """An unexpected exception from the publisher records FAILED, no retry."""
    pc = _post_channel()
    use_case, _, pc_repo, *_ = _wire(
        post_channel=pc,
        platform="twitter",
        raise_exc=RuntimeError("boom"),
    )

    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))

    assert output.success is False
    assert output.error == "boom"
    last_saved = pc_repo.save.await_args.args[0]
    assert last_saved.status == PostChannelStatus.FAILED


async def test_publish_missing_post_channel_returns_failure() -> None:
    """A missing post-channel row returns a structured failure."""
    use_case, *_ = _wire(post_channel=None, platform=None)
    output = await use_case.execute(PublishPostChannelInput(post_channel_id=uuid4()))
    assert output.success is False
    assert output.status == PostChannelStatus.FAILED


async def test_publish_unknown_platform_records_failure() -> None:
    """When the platform lookup fails the row is marked FAILED."""
    pc = _post_channel()
    use_case, _, pc_repo, *_ = _wire(post_channel=pc, platform=None)
    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))
    assert output.success is False
    last_saved = pc_repo.save.await_args.args[0]
    assert last_saved.status == PostChannelStatus.FAILED


async def test_publish_already_published_is_idempotent() -> None:
    """A PUBLISHED row is returned as-is, with no side effects."""
    pc = _post_channel()
    pc.status = PostChannelStatus.PUBLISHED
    use_case, _, pc_repo, _, _, publisher = _wire(post_channel=pc, platform="twitter", result=None)
    output = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))
    assert output.success is True
    assert output.status == PostChannelStatus.PUBLISHED
    publisher.publish_post_channel.assert_not_awaited()
    pc_repo.save.assert_not_awaited()


async def test_publish_dispatches_on_channel_provider() -> None:
    """ADR-016: the factory is asked for (platform, stored provider), not platform alone."""
    pc = _post_channel()
    use_case, _post_repo, _pc_repo, factory, _lookup, _publisher = _wire(
        post_channel=pc,
        platform="instagram",
        provider="postforme",
        result=PublishResult(success=True, platform_post_id="ig-1"),
    )

    await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))

    assert factory.calls == [("instagram", "postforme")]


async def test_publish_persists_provider_post_id_on_timeout() -> None:
    """A provider post id from a timed-out attempt is kept for webhook reconcile."""
    pc = _post_channel()
    use_case, _post_repo, pc_repo, _factory, _lookup, _publisher = _wire(
        post_channel=pc,
        platform="tiktok",
        provider="postforme",
        result=PublishResult(
            success=False,
            error="still processing",
            retry_after=60,
            provider_post_id="sp_123",
        ),
    )

    out = await use_case.execute(PublishPostChannelInput(post_channel_id=pc.id))

    assert out.success is False
    saved = pc_repo.save.await_args_list[-1].args[0]
    assert saved.provider_post_id == "sp_123"
