"""Unit tests for the scheduler runner and its worker wiring (#54).

No Redis, database or network: the lock, the ARQ client and the poll step are
replaced with fakes. The real Redis and Postgres paths are covered in
``tests/integration/test_scheduler_poller.py``.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest

import core.worker as worker
from modules.scheduler.frameworks import scheduler as runner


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


def _state(*results: bool | Exception) -> runner.SchedulerState:
    leadership, _ = _leadership(*results)
    return runner.SchedulerState(leadership=leadership, arq=AsyncMock())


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
    state = _state(False, True)

    await runner._gdpr_purge(state)
    state.arq.enqueue_job.assert_not_awaited()

    await runner._gdpr_purge(state)
    state.arq.enqueue_job.assert_awaited_once()
    args, kwargs = state.arq.enqueue_job.await_args
    assert args == ("gdpr_purge_job",)
    assert kwargs["_job_id"].startswith("gdpr-purge:")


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
async def test_start_registers_the_tick_and_daily_jobs_and_stop_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = FakeLock(*([True] * 5))
    monkeypatch.setattr(runner, "SchedulerLeaderLock", lambda _redis: lock)
    monkeypatch.setattr(runner, "get_redis", lambda: object())
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(return_value=0))

    handle = runner.start_scheduler(AsyncMock())
    try:
        jobs = {job.id: job for job in handle.scheduler.get_jobs()}
        assert set(jobs) == {
            "postweave-scheduler-tick",
            "postweave-token-refresh",
            "postweave-gdpr-purge",
        }
        assert jobs["postweave-scheduler-tick"].trigger.interval.total_seconds() == 30
        refresh_hours = {f.name: str(f) for f in jobs["postweave-token-refresh"].trigger.fields}[
            "hour"
        ]
        assert refresh_hours == "*/4"
        handle.state.leadership.leading = True  # as after a tick
    finally:
        await runner.stop_scheduler(handle)

    assert handle.scheduler.running is False
    assert lock.released == 1


@pytest.mark.asyncio
async def test_stop_waits_for_in_flight_work_before_releasing_the_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = FakeLock(True, True)
    monkeypatch.setattr(runner, "SchedulerLeaderLock", lambda _redis: lock)
    monkeypatch.setattr(runner, "get_redis", lambda: object())
    monkeypatch.setattr(runner, "poll_and_enqueue", AsyncMock(return_value=0))
    handle = runner.start_scheduler(AsyncMock())
    handle.state.leadership.leading = True
    order: list[str] = []

    async def work() -> None:
        await asyncio.sleep(0.01)
        order.append("work done")

    task = asyncio.ensure_future(work())
    handle.state.in_flight.add(task)
    task.add_done_callback(handle.state.in_flight.discard)
    real_release = lock.release

    async def release() -> bool:
        order.append("released")
        return await real_release()

    monkeypatch.setattr(lock, "release", release)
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
