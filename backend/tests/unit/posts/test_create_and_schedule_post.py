"""Unit tests for :class:`CreateAndSchedulePostUseCase`.

Uses an in-memory unit of work whose writes only become visible on commit,
so rollback behaviour is tested for real.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from core.exceptions import ValidationError
from modules.posts.entities.channel_targeting import TargetChannel
from modules.posts.entities.exceptions import (
    ChannelResolutionError,
    ContentTooLongError,
    DuplicateRequestInProgressError,
    MediaNotAttachableError,
    ScheduledTimeInPastError,
)
from modules.posts.entities.post import Post, PostStatus
from modules.posts.entities.post_channel import PostChannel
from modules.posts.entities.post_content import public_content, stored_target_channel_ids
from modules.posts.entities.publish_rules import PostableMedia
from modules.posts.use_cases import create_and_schedule_post as module
from modules.posts.use_cases.create_and_schedule_post import (
    CreateAndSchedulePostInput,
    CreateAndSchedulePostUseCase,
)
from modules.posts.use_cases.ports import (
    ChannelDirectory,
    IdempotencyStore,
    PostChannelRepository,
    PostingTx,
    PostingUnitOfWork,
    PostMediaRepository,
    PostRepository,
    Reservation,
    StoredScheduleResult,
    WorkspaceDirectory,
)

# ---------------------------------------------------------------------------
# In-memory world + fakes
# ---------------------------------------------------------------------------


@dataclass
class World:
    """Committed state, plus lookups the directories serve."""

    posts: dict[UUID, Post] = field(default_factory=dict)
    post_channels: list[PostChannel] = field(default_factory=list)
    post_media: list[tuple[UUID, UUID, int]] = field(default_factory=list)
    channels: list[TargetChannel] = field(default_factory=list)
    media: list[PostableMedia] = field(default_factory=list)
    timezone: str = "Asia/Colombo"
    commits: int = 0
    rollbacks: int = 0
    fail_on_link: bool = False
    slow_link: bool = False


class FakePosts(PostRepository):
    def __init__(self, staged: dict[UUID, Post]) -> None:
        self.staged = staged

    async def get_by_id(self, post_id: UUID) -> Post | None:
        post = self.staged.get(post_id)
        return copy.deepcopy(post) if post and post.deleted_at is None else None

    async def save(self, post: Post) -> None:
        self.staged[post.id] = copy.deepcopy(post)

    async def list_by_workspace(self, *a: object, **k: object) -> list[Post]:
        raise NotImplementedError

    async def list_calendar(self, *a: object, **k: object) -> list[Post]:
        raise NotImplementedError

    async def list_queue(self, *a: object, **k: object) -> list[Post]:
        raise NotImplementedError

    async def list_due(self, *a: object, **k: object) -> list[Post]:
        raise NotImplementedError


class FakePostChannels(PostChannelRepository):
    def __init__(self, staged: list[PostChannel]) -> None:
        self.staged = staged

    async def save_many(self, post_channels: list[PostChannel]) -> None:
        self.staged.extend(post_channels)

    async def get_by_id(self, *a: object) -> PostChannel | None:
        raise NotImplementedError

    async def get_by_provider_post_id(self, *a: object) -> PostChannel | None:
        raise NotImplementedError

    async def list_by_post(self, *a: object) -> list[PostChannel]:
        raise NotImplementedError

    async def save(self, *a: object) -> None:
        raise NotImplementedError

    async def delete_for_post(self, *a: object) -> None:
        raise NotImplementedError

    async def list_stranded(self, *a: object, **kw: object) -> list[PostChannel]:
        raise NotImplementedError


class FakePostMedia(PostMediaRepository):
    def __init__(self, staged: list[tuple[UUID, UUID, int]], world: World) -> None:
        self.staged, self.world = staged, world

    async def link(self, post_id: UUID, media_ids: list[UUID]) -> None:
        if self.world.slow_link:
            await asyncio.sleep(10)
        if self.world.fail_on_link:
            raise RuntimeError("db exploded")
        self.staged.extend((post_id, m, i) for i, m in enumerate(media_ids))


class FakeChannels(ChannelDirectory):
    def __init__(self, world: World) -> None:
        self.world = world
        self.asked: list[UUID] = []

    async def list_for_workspace(self, workspace_id: UUID) -> list[TargetChannel]:
        self.asked.append(workspace_id)
        return list(self.world.channels)


class FakeWorkspace(WorkspaceDirectory):
    def __init__(self, world: World) -> None:
        self.world = world

    async def get_timezone(self, workspace_id: UUID) -> str:
        return self.world.timezone

    async def get_media(self, workspace_id: UUID, media_ids: list[UUID]) -> list[PostableMedia]:
        return [m for m in self.world.media if m.id in media_ids]


class FakeUoW(PostingUnitOfWork):
    def __init__(self, world: World) -> None:
        self.world = world
        self.channel_dirs: list[FakeChannels] = []

    def begin(self) -> AbstractAsyncContextManager[PostingTx]:
        return self._begin()

    @asynccontextmanager
    async def _begin(self) -> AsyncIterator[PostingTx]:
        staged_posts = copy.deepcopy(self.world.posts)
        staged_pcs = list(self.world.post_channels)
        staged_media = list(self.world.post_media)
        channels = FakeChannels(self.world)
        self.channel_dirs.append(channels)
        try:
            yield PostingTx(
                posts=FakePosts(staged_posts),
                post_channels=FakePostChannels(staged_pcs),
                post_media=FakePostMedia(staged_media, self.world),
                channels=channels,
                workspace=FakeWorkspace(self.world),
            )
        except BaseException:
            self.world.rollbacks += 1
            raise
        self.world.posts, self.world.post_channels = staged_posts, staged_pcs
        self.world.post_media = staged_media
        self.world.commits += 1


class FakeIdempotency(IdempotencyStore):
    def __init__(self) -> None:
        self.values: dict[str, tuple[str, object]] = {}
        self.released: list[str] = []
        self.fail_complete = False

    async def reserve(self, key: str) -> Reservation:
        current = self.values.get(key)
        if current is None:
            token = str(uuid4())
            self.values[key] = ("pending", token)
            return Reservation(token=token)
        state, value = current
        if state == "done":
            assert isinstance(value, StoredScheduleResult)
            return Reservation(existing=value)
        return Reservation(in_progress=True)

    async def complete(self, key: str, token: str, result: StoredScheduleResult) -> None:
        if self.fail_complete:
            raise ConnectionError("redis down")
        if self.values.get(key) == ("pending", token):
            self.values[key] = ("done", result)

    async def release(self, key: str, token: str) -> None:
        self.released.append(key)
        if self.values.get(key) == ("pending", token):
            del self.values[key]

    async def forget(self, key: str, post_id: UUID) -> None:
        value = self.values.get(key)
        if value is not None and value[0] == "done" and value[1].post_id == post_id:
            del self.values[key]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

WS = uuid4()
USER = uuid4()


def _channel(platform: str, active: bool = True) -> TargetChannel:
    return TargetChannel(id=uuid4(), platform=platform, name=f"{platform}-acct", is_active=active)


def _tomorrow() -> datetime:
    return datetime.now(UTC) + timedelta(days=1)


def _media(world: World, ready: bool = True) -> PostableMedia:
    """Add a media asset owned by the test workspace and return it."""
    media = PostableMedia(id=uuid4(), workspace_id=WS, is_ready=ready)
    world.media.append(media)
    return media


def _setup(
    channels: list[TargetChannel] | None = None,
) -> tuple[CreateAndSchedulePostUseCase, World, FakeUoW, FakeIdempotency]:
    world = World(channels=channels if channels is not None else [_channel("twitter")])
    uow, idem = FakeUoW(world), FakeIdempotency()
    return CreateAndSchedulePostUseCase(uow, idem), world, uow, idem


def _input(**overrides: object) -> CreateAndSchedulePostInput:
    values: dict[str, object] = {
        "workspace_id": WS,
        "created_by": USER,
        "platforms": ["twitter"],
        "text": "Hello world",
        "scheduled_at": _tomorrow(),
        "idempotency_scope": "session-1",
        "source": "compose",
    }
    values.update(overrides)
    return CreateAndSchedulePostInput(**values)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_creates_schedules_and_commits_once() -> None:
    uc, world, uow, idem = _setup()
    out = await uc.execute(_input())

    assert world.commits == 1 and world.rollbacks == 0
    post = world.posts[out.post_id]
    assert post.status == PostStatus.SCHEDULED
    assert post.workspace_id == WS and post.created_by == USER
    assert post.user_timezone == "Asia/Colombo" == out.user_timezone
    assert public_content(post.content) == {
        "twitter": {"text": "Hello world", "media_asset_ids": []}
    }
    assert stored_target_channel_ids(post.content) == [world.channels[0].id]
    assert [pc.channel_id for pc in world.post_channels] == [world.channels[0].id]
    assert out.replayed is False and out.channels == world.channels
    assert uow.channel_dirs[0].asked == [WS]  # only the caller's workspace is consulted
    assert all(state == "done" for state, _ in idem.values.values())


async def test_converts_offset_time_to_utc() -> None:
    uc, _, _, _ = _setup()
    local = (datetime.now(UTC) + timedelta(days=2)).astimezone(
        timezone(timedelta(hours=5, minutes=30))
    )
    out = await uc.execute(_input(scheduled_at=local))
    assert out.scheduled_at_utc == local.astimezone(UTC)
    assert out.scheduled_at_utc.utcoffset() == timedelta(0)


async def test_naive_time_is_rejected_before_any_transaction() -> None:
    uc, world, _, _ = _setup()
    with pytest.raises(ValidationError, match="timezone"):
        await uc.execute(_input(scheduled_at=datetime.now() + timedelta(days=1)))
    assert world.commits == world.rollbacks == 0


async def test_overrides_and_media_are_saved_with_positions() -> None:
    ig, x = _channel("instagram"), _channel("twitter")
    uc, world, _, _ = _setup([ig, x])
    m1, m2 = _media(world).id, _media(world).id
    out = await uc.execute(
        _input(
            platforms=["instagram", "twitter"],
            text="Long caption for Instagram",
            platform_overrides={"twitter": "Short tweet"},
            media_ids=[m2, m1, m2],
        )
    )
    content = public_content(world.posts[out.post_id].content)
    assert content["twitter"]["text"] == "Short tweet"
    assert content["instagram"]["text"] == "Long caption for Instagram"
    assert content["instagram"]["media_asset_ids"] == [str(m2), str(m1)]
    assert world.post_media == [(out.post_id, m2, 0), (out.post_id, m1, 1)]


async def test_explicit_user_timezone_wins_and_invalid_falls_back_to_utc() -> None:
    uc, _, _, _ = _setup()
    out = await uc.execute(_input(user_timezone="Europe/Paris", idempotency_scope=None))
    assert out.user_timezone == "Europe/Paris"

    uc, world, _, _ = _setup()
    world.timezone = "Not/AZone"
    out = await uc.execute(_input(idempotency_scope=None))
    assert out.user_timezone == "UTC"


async def test_channel_problem_saves_nothing_and_frees_nothing_it_never_took() -> None:
    uc, world, _, idem = _setup([_channel("twitter", active=False)])
    with pytest.raises(ChannelResolutionError):
        await uc.execute(_input())
    assert world.posts == {} and world.rollbacks == 1
    assert idem.values == {}


async def test_past_time_rolls_back_the_draft_and_releases_the_key() -> None:
    uc, world, _, idem = _setup()
    with pytest.raises(ScheduledTimeInPastError):
        await uc.execute(_input(scheduled_at=datetime.now(UTC) - timedelta(minutes=1)))
    assert world.posts == {} and world.post_channels == []
    assert world.rollbacks == 1 and idem.values == {} and len(idem.released) == 1


async def test_failure_after_create_rolls_everything_back() -> None:
    uc, world, _, idem = _setup([_channel("instagram")])
    world.fail_on_link = True
    m = _media(world)
    with pytest.raises(RuntimeError):
        await uc.execute(_input(platforms=["instagram"], media_ids=[m.id]))
    assert world.posts == {} and world.post_channels == [] and world.post_media == []
    assert idem.values == {}


async def test_required_and_not_ready_media_are_rejected() -> None:
    uc, world, _, _ = _setup([_channel("instagram")])
    with pytest.raises(MediaNotAttachableError, match="need at least one"):
        await uc.execute(_input(platforms=["instagram"]))

    pending = _media(world, ready=False)
    with pytest.raises(MediaNotAttachableError, match="still processing"):
        await uc.execute(_input(platforms=["instagram"], media_ids=[pending.id]))
    assert world.posts == {}


async def test_text_too_long_is_rejected_before_db() -> None:
    uc, world, _, _ = _setup()
    with pytest.raises(ContentTooLongError):
        await uc.execute(_input(text="a" * 281))
    assert world.commits == world.rollbacks == 0


async def test_identical_repeat_returns_existing_post_without_creating() -> None:
    uc, world, _, _ = _setup()
    when = _tomorrow()
    first = await uc.execute(_input(scheduled_at=when, text="Hello world"))
    again = await uc.execute(
        _input(scheduled_at=when, text="  Hello world\r\n", platforms=["TWITTER"])
    )
    assert again.replayed is True and again.post_id == first.post_id
    assert len(world.posts) == 1 and len(world.post_channels) == 1


async def test_different_text_time_or_scope_creates_a_new_post() -> None:
    uc, world, _, _ = _setup()
    when = _tomorrow()
    await uc.execute(_input(scheduled_at=when))
    await uc.execute(_input(scheduled_at=when, text="Different"))
    await uc.execute(_input(scheduled_at=when + timedelta(hours=1)))
    await uc.execute(_input(scheduled_at=when, idempotency_scope="session-2"))
    assert len(world.posts) == 4


async def test_no_scope_means_no_repeat_protection() -> None:
    uc, world, _, idem = _setup()
    when = _tomorrow()
    await uc.execute(_input(scheduled_at=when, idempotency_scope=None))
    await uc.execute(_input(scheduled_at=when, idempotency_scope=None))
    assert len(world.posts) == 2 and idem.values == {}


async def test_stale_stored_result_is_forgotten_and_post_recreated() -> None:
    uc, world, _, _ = _setup()
    when = _tomorrow()
    first = await uc.execute(_input(scheduled_at=when))
    world.posts[first.post_id].deleted_at = datetime.now(UTC)  # user deleted it

    second = await uc.execute(_input(scheduled_at=when))
    assert second.replayed is False and second.post_id != first.post_id


async def test_unscheduled_post_does_not_count_as_existing() -> None:
    uc, world, _, _ = _setup()
    when = _tomorrow()
    first = await uc.execute(_input(scheduled_at=when))
    world.posts[first.post_id].unschedule()

    second = await uc.execute(_input(scheduled_at=when))
    assert second.post_id != first.post_id


async def test_concurrent_identical_request_is_refused() -> None:
    uc, _, _, idem = _setup()
    when = _tomorrow()
    await uc.execute(_input(scheduled_at=when))
    # Turn the stored "done" back into someone else's pending claim.
    key = next(iter(idem.values))
    idem.values[key] = ("pending", "someone-else")
    with pytest.raises(DuplicateRequestInProgressError):
        await uc.execute(_input(scheduled_at=when))
    assert idem.values[key] == ("pending", "someone-else")  # not released by us


async def test_idempotency_complete_failure_still_reports_success() -> None:
    uc, world, _, idem = _setup()
    idem.fail_complete = True
    out = await uc.execute(_input())
    assert out.post_id in world.posts


async def test_cancellation_rolls_back_and_releases_the_key() -> None:
    uc, world, _, idem = _setup([_channel("instagram")])
    world.slow_link = True
    m = _media(world)
    task = asyncio.create_task(uc.execute(_input(platforms=["instagram"], media_ids=[m.id])))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert idem.values == {} and world.posts == {} and world.rollbacks == 1


async def test_metric_counted_once_and_not_on_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, dict[str, str]]] = []

    class Counter:
        def add(self, amount: int, attributes: dict[str, str]) -> None:
            calls.append((amount, attributes))

    monkeypatch.setattr(module, "_scheduled_counter", Counter())
    uc, _, _, _ = _setup()
    when = _tomorrow()
    await uc.execute(_input(scheduled_at=when))
    await uc.execute(_input(scheduled_at=when))
    assert calls == [(1, {"source": "compose"})]


async def test_forget_of_a_stale_result_keeps_a_newer_claim() -> None:
    idem = FakeIdempotency()
    stale = uuid4()
    idem.values["k"] = ("pending", "newer-claim")
    await idem.forget("k", stale)
    assert idem.values["k"] == ("pending", "newer-claim")
