"""Unit tests for the scheduler runner and its worker wiring (#54).

No Redis, database or network: the lock, the ARQ client and the poll step are
replaced with fakes. The real Redis and Postgres paths are covered in
``tests/integration/test_scheduler_poller.py``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

import core.worker as worker
from modules.scheduler.frameworks import scheduler as runner
from modules.scheduler.use_cases.poll_due_posts import DuePostChannel


class FakeRedis:
    """Dict-backed stand-in for the few Redis calls the scheduler makes."""

    def __init__(self, **values: str) -> None:
        self.values: dict[str, str] = dict(values)

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: Any, ex: int | None = None) -> bool:
        self.values[key] = str(value)
        return True


class FakeLock:
    """Stands in for :class:`SchedulerLeaderLock`; ``results`` feed each check."""

    token = "host:1:abc"

    def __init__(self, *results: bool | Exception) -> None:
        self.results = list(results)
        self.released = 0

    async def acquire_or_extend(self) -> bool:
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def release(self) -> bool:
        self.released += 1
        return True


def _leadership(*results: bool | Exception) -> tuple[runner.Leadership, FakeLock]:
    lock = FakeLock(*results)
    return runner.Leadership(lock), lock  # type: ignore[arg-type]


def _arq() -> AsyncMock:
    arq = AsyncMock()
    arq.default_queue_name = "postweave:jobs"
    arq.zcard.return_value = 0
    return arq


def _state(*results: bool | Exception, redis: FakeRedis | None = None) -> runner.SchedulerState:
    leadership, _ = _leadership(*results)
    return runner.SchedulerState(leadership=leadership, arq=_arq(), redis=redis or FakeRedis())  # type: ignore[arg-type]


def _item(minutes: int = 0) -> DuePostChannel:
    when = datetime(2026, 12, 28, 10, 0, tzinfo=UTC) + timedelta(minutes=minutes)
    return DuePostChannel(
        post_id=uuid4(), post_channel_id=uuid4(), channel_id=uuid4(), scheduled_at_utc=when
    )


def _patch_start(monkeypatch: pytest.MonkeyPatch, lock: FakeLock) -> None:
    """Make start_scheduler use ``lock``, a fake Redis and a no-op poll."""
    monkeypatch.setattr(runner, "SchedulerLeaderLock", lambda _redis: lock)
    monkeypatch.setattr(runner, "get_redis", FakeRedis)
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(return_value=0))
    monkeypatch.setattr(runner, "catch_up", AsyncMock())


# ---------------------------------------------------------------------------
# Leadership
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_leadership_follows_the_lock_and_treats_redis_errors_as_not_leading() -> None:
    leadership, _ = _leadership(True, True, ConnectionError("redis down"), False, True)
    assert [await leadership.check() for _ in range(5)] == [True, True, False, False, True]


@pytest.mark.asyncio
async def test_release_only_gives_up_a_lock_this_process_holds() -> None:
    leadership, lock = _leadership(False, True)
    await leadership.check()
    await leadership.release()
    assert lock.released == 0

    await leadership.check()
    await leadership.release()
    assert lock.released == 1
    assert leadership.leading is False


@pytest.mark.asyncio
async def test_newly_acquired_is_set_only_when_leadership_is_gained() -> None:
    leadership, _ = _leadership(False, True, True)
    await leadership.check()
    assert leadership.newly_acquired is False
    await leadership.check()
    assert leadership.newly_acquired is True
    leadership.newly_acquired = False  # consumed by the tick
    await leadership.check()
    assert leadership.newly_acquired is False


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tick_polls_only_while_leading(monkeypatch: pytest.MonkeyPatch) -> None:
    poll = AsyncMock(return_value=1)
    monkeypatch.setattr(runner, "poll_and_enqueue", poll)
    state = _state(False, True)

    await runner._tick(state)
    poll.assert_not_awaited()

    await runner._tick(state)
    poll.assert_awaited_once_with(state.arq)


@pytest.mark.asyncio
async def test_a_failing_poll_is_logged_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    """APScheduler would otherwise log a bare traceback; the next tick retries."""
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(side_effect=RuntimeError("db")))
    await runner._tick(_state(True))


@pytest.mark.asyncio
async def test_gdpr_purge_is_enqueued_once_per_day_by_the_leader_only() -> None:
    state = _state(False, True, True)

    await runner._gdpr_purge(state)
    state.arq.enqueue_job.assert_not_awaited()

    await runner._gdpr_purge(state)
    state.arq.enqueue_job.assert_awaited_once()
    args, kwargs = state.arq.enqueue_job.await_args
    assert args == ("gdpr_purge_job",)
    assert kwargs["_job_id"].startswith("gdpr-purge:")

    await runner._gdpr_purge(state)  # same day: the marker stops a second enqueue
    state.arq.enqueue_job.assert_awaited_once()


@pytest.mark.asyncio
async def test_token_refresh_runs_for_the_leader_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from modules.channels.shared.frameworks import worker as channels_worker

    refresh = AsyncMock(return_value={})
    monkeypatch.setattr(channels_worker, "enqueue_due_refreshes", refresh)
    state = _state(False, True)

    await runner._token_refresh(state)
    refresh.assert_not_awaited()

    await runner._token_refresh(state)
    refresh.assert_awaited_once_with(state.arq)
    assert runner.TOKEN_REFRESH_MARKER in state.redis.values  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_a_failing_job_is_counted_and_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    added: list[tuple[int, dict[str, str]]] = []
    monkeypatch.setattr(
        runner._job_failed_counter, "add", lambda n, attrs: added.append((n, attrs))
    )
    state = _state(True)
    state.arq.enqueue_job.side_effect = ConnectionError("redis down")

    await runner._gdpr_purge(state)

    assert added == [(1, {"job": "gdpr_purge"})]


# ---------------------------------------------------------------------------
# Enqueueing
# ---------------------------------------------------------------------------


def test_publish_job_id_is_per_post_channel_and_schedule() -> None:
    a, b = _item(), _item()
    assert runner.publish_job_id(a) != runner.publish_job_id(b)
    assert runner.publish_job_id(a) == runner.publish_job_id(a)
    moved = DuePostChannel(
        post_id=a.post_id,
        post_channel_id=a.post_channel_id,
        channel_id=a.channel_id,
        scheduled_at_utc=(a.scheduled_at_utc or datetime.now(UTC)) + timedelta(hours=1),
    )
    assert runner.publish_job_id(moved) != runner.publish_job_id(a)


@pytest.mark.asyncio
async def test_a_failed_enqueue_does_not_stop_the_rest_and_is_logged_by_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [_item(0), _item(1), _item(2)]
    arq = _arq()
    arq.enqueue_job.side_effect = [object(), ConnectionError("blip"), object()]
    logged: list[dict[str, Any]] = []
    monkeypatch.setattr(runner.logger, "error", lambda event, **kw: logged.append(kw))

    count = await runner._enqueue_publishes(arq, items, source="tick")

    assert count == 2
    assert arq.enqueue_job.await_count == 3
    assert logged[0]["post_channel_ids"] == [str(items[1].post_channel_id)]
    assert logged[0]["post_ids"] == [str(items[1].post_id)]
    kwargs = arq.enqueue_job.await_args_list[0].kwargs
    assert kwargs["_job_id"] == runner.publish_job_id(items[0])


@pytest.mark.asyncio
async def test_an_existing_job_id_is_not_counted_as_enqueued() -> None:
    arq = _arq()
    arq.enqueue_job.return_value = None  # ARQ: a job with this id already exists
    assert await runner._enqueue_publishes(arq, [_item()], source="sweeper") == 0


@pytest.mark.asyncio
async def test_the_tick_records_queue_depth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(return_value=0))
    recorded: list[tuple[int, dict[str, str]]] = []
    monkeypatch.setattr(
        runner._queue_depth_gauge, "set", lambda v, attrs: recorded.append((v, attrs))
    )
    state = _state(True)
    state.arq.zcard.return_value = 7

    await runner._tick(state)

    assert recorded == [(7, {"queue": "postweave:jobs"})]


@pytest.mark.asyncio
async def test_a_queue_depth_failure_does_not_block_publishing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    poll = AsyncMock(return_value=0)
    monkeypatch.setattr(runner, "poll_and_enqueue", poll)
    state = _state(True)
    state.arq.zcard.side_effect = ConnectionError("redis down")

    await runner._tick(state)

    poll.assert_awaited_once()


# ---------------------------------------------------------------------------
# Catch-up after a leadership change
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_becoming_leader_triggers_one_catch_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(return_value=0))
    catch_up = AsyncMock()
    monkeypatch.setattr(runner, "catch_up", catch_up)
    state = _state(*([True] * 6))

    await runner._tick(state)
    await runner._tick(state)

    catch_up.assert_awaited_once_with(state)


@pytest.mark.asyncio
async def test_catch_up_runs_a_missed_refresh_and_purge(monkeypatch: pytest.MonkeyPatch) -> None:
    refresh = AsyncMock()
    purge = AsyncMock()
    monkeypatch.setattr(runner, "run_token_refresh", refresh)
    monkeypatch.setattr(runner, "run_gdpr_purge", purge)
    stale = int((datetime.now(UTC) - timedelta(hours=5)).timestamp())
    state = _state(redis=FakeRedis(**{runner.TOKEN_REFRESH_MARKER: str(stale)}))

    await runner.catch_up(state)

    refresh.assert_awaited_once_with(state)
    if datetime.now(UTC).hour >= runner.GDPR_PURGE_HOUR_UTC:
        purge.assert_awaited_once_with(state)
    else:
        purge.assert_not_awaited()


@pytest.mark.asyncio
async def test_catch_up_skips_a_refresh_that_ran_recently(monkeypatch: pytest.MonkeyPatch) -> None:
    refresh = AsyncMock()
    monkeypatch.setattr(runner, "run_token_refresh", refresh)
    monkeypatch.setattr(runner, "run_gdpr_purge", AsyncMock())
    recent = int((datetime.now(UTC) - timedelta(hours=1)).timestamp())
    state = _state(redis=FakeRedis(**{runner.TOKEN_REFRESH_MARKER: str(recent)}))

    await runner.catch_up(state)

    refresh.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelling_a_running_tick_does_not_cancel_its_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """APScheduler cancels jobs on shutdown; a half-done tick would strand posts."""
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def slow_poll(_arq: Any) -> int:
        started.set()
        await release.wait()
        finished.set()
        return 1

    monkeypatch.setattr(runner, "poll_and_enqueue", slow_poll)
    state = _state(True)
    job = asyncio.ensure_future(runner._tick(state))
    await started.wait()

    job.cancel()
    await asyncio.gather(job, return_exceptions=True)
    assert len(state.in_flight) == 1

    release.set()
    await asyncio.wait(set(state.in_flight))
    assert finished.is_set()
    assert state.in_flight == set()


# ---------------------------------------------------------------------------
# Start / stop
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_start_registers_the_jobs_in_utc_and_stop_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = FakeLock(*([True] * 5))
    _patch_start(monkeypatch, lock)

    handle = runner.start_scheduler(_arq())
    try:
        jobs = {job.id: job for job in handle.scheduler.get_jobs()}
        assert set(jobs) == {
            "postweave-scheduler-tick",
            "postweave-publish-sweeper",
            "postweave-token-refresh",
            "postweave-gdpr-purge",
        }
        assert jobs["postweave-scheduler-tick"].trigger.interval.total_seconds() == 30
        assert jobs["postweave-publish-sweeper"].trigger.interval.total_seconds() == 300
        for cron_id in ("postweave-token-refresh", "postweave-gdpr-purge"):
            job = jobs[cron_id]
            # Built triggers don't inherit the scheduler's zone (#71 review).
            assert job.trigger.timezone.utcoffset(datetime(2026, 7, 1)) == timedelta(0)
            assert str(job.trigger.timezone) == "UTC"
            # Late runs still run instead of being silently skipped.
            assert job.misfire_grace_time == runner.CRON_MISFIRE_GRACE_SECONDS
        refresh_fields = {f.name: str(f) for f in jobs["postweave-token-refresh"].trigger.fields}
        assert refresh_fields["hour"] == "*/4"
        gdpr_fields = {f.name: str(f) for f in jobs["postweave-gdpr-purge"].trigger.fields}
        assert gdpr_fields["hour"] == str(runner.GDPR_PURGE_HOUR_UTC)
        handle.state.leadership.leading = True  # as after a tick
    finally:
        await runner.stop_scheduler(handle)

    assert handle.scheduler.running is False
    assert lock.released == 1


@pytest.mark.asyncio
async def test_stop_waits_for_in_flight_work_before_releasing_the_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = FakeLock(*([True] * 5))
    _patch_start(monkeypatch, lock)
    order: list[str] = []
    started = asyncio.Event()

    async def slow_poll(_arq: Any) -> int:
        started.set()
        await asyncio.sleep(0.01)
        order.append("work done")
        return 0

    monkeypatch.setattr(runner, "poll_and_enqueue", slow_poll)
    real_release = lock.release

    async def release() -> bool:
        order.append("released")
        return await real_release()

    monkeypatch.setattr(lock, "release", release)
    # The startup tick (next_run_time=now) is the in-flight work.
    handle = runner.start_scheduler(_arq())
    await started.wait()
    await runner.stop_scheduler(handle)

    assert order == ["work done", "released"]


# ---------------------------------------------------------------------------
# Worker wiring
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_worker_starts_the_scheduler_with_its_own_client_and_stops_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[Any] = []
    stopped: list[Any] = []
    handle = object()

    def fake_start(arq: Any) -> Any:
        started.append(arq)
        return handle

    async def fake_stop(h: Any) -> None:
        stopped.append(h)

    async def no_heartbeat(_worker_id: str) -> None:
        return None

    imported: list[bool] = []
    from core import orm_registry

    monkeypatch.setattr(orm_registry, "import_all_models", lambda: imported.append(True))
    monkeypatch.setattr(runner, "start_scheduler", fake_start)
    monkeypatch.setattr(runner, "stop_scheduler", fake_stop)
    monkeypatch.setattr(worker, "init_telemetry", lambda: None)
    monkeypatch.setattr(worker, "_heartbeat_loop", no_heartbeat)
    ctx: dict[str, Any] = {"redis": object()}

    await worker.on_startup(ctx)
    assert imported == [True]  # every ORM model, so foreign keys resolve
    assert started == [ctx["redis"]]

    await worker.on_shutdown(ctx)
    assert stopped == [handle]


def test_worker_id_is_host_and_process() -> None:
    host, pid = worker._worker_id().rsplit(":", 1)
    assert host
    assert pid.isdigit()


def test_tiktok_refresh_window_is_wider_than_the_refresh_cadence() -> None:
    """Otherwise a 24-hour TikTok token can expire between two refresh runs (ADR-007)."""
    from modules.channels.shared.frameworks.worker import TIKTOK_REFRESH_WINDOW_HOURS

    assert TIKTOK_REFRESH_WINDOW_HOURS > runner.TOKEN_REFRESH_EVERY_HOURS
