"""APScheduler-driven scheduler — Layer 4 (ADR-005, ADR-007, ADR-009).

Started by the ARQ worker (``core/worker.py`` ``on_startup``) and stopped on
worker shutdown. Every worker process runs one, and the Redis leader lock
makes sure only one of them acts:

* every 30 seconds, :func:`poll_and_enqueue` finds SCHEDULED posts whose
  ``scheduled_at_utc <= now``, marks them PUBLISHING
  (:class:`PollDuePostsUseCase`) and enqueues an ARQ ``publish_post_job`` per
  fan-out row;
* every 4 hours, the token refresh pass enqueues ``refresh_token_job`` for channels
  whose tokens expire soon (ADR-007);
* nightly, ``gdpr_purge_job`` is enqueued to hard-delete data past its
  grace period (ADR-009).

Leadership is sticky (see :mod:`core.scheduler_lock`): the leader extends
``scheduler:leader_lock`` on every tick, so the key doubles as the ADR-005
health signal.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from arq.connections import ArqRedis

from core.db import session_scope
from core.redis_client import get_redis
from core.scheduler_lock import SchedulerLeaderLock
from core.telemetry import get_logger, get_meter, get_tracer
from modules.posts.interface_adapters.repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostRepository,
)

from ..use_cases.poll_due_posts import PollDuePostsInput, PollDuePostsUseCase

logger = get_logger(__name__)
_tracer = get_tracer(__name__)
_enqueued_counter = get_meter(__name__).create_counter(
    "scheduler.publish_jobs.enqueued",
    unit="1",
    description="publish_post_job jobs enqueued by the scheduler tick.",
)

POLL_INTERVAL_SECONDS = 30
# Every 4 hours, at fixed UTC hours (00:00, 04:00, ...) so restarts don't delay
# it. Must stay below TikTok's refresh window (TIKTOK_REFRESH_WINDOW_HOURS, 6),
# or 24-hour TikTok tokens can expire between runs (ADR-007).
TOKEN_REFRESH_EVERY_HOURS = 4
GDPR_PURGE_HOUR_UTC = 3
SHUTDOWN_GRACE_SECONDS = 30


class Leadership:
    """Tracks whether this process leads, logging each change of leadership."""

    def __init__(self, lock: SchedulerLeaderLock) -> None:
        """Wrap ``lock``; one instance per process, reused on every tick."""
        self._lock = lock
        self.leading = False

    async def check(self) -> bool:
        """Keep or take the leader lock; return True if this process leads.

        A Redis error counts as not leading for this tick.
        """
        try:
            leading = await self._lock.acquire_or_extend()
        except Exception as exc:  # noqa: BLE001 — retried on the next tick
            logger.warning("scheduler.leadership.check_failed", error=str(exc))
            leading = False
        if leading != self.leading:
            event = "scheduler.leadership.acquired" if leading else "scheduler.leadership.lost"
            logger.info(event, holder=self._lock.token)
        self.leading = leading
        return leading

    async def release(self) -> None:
        """Give up the lock if held, so another process can lead right away."""
        if not self.leading:
            return
        try:
            await self._lock.release()
        except Exception as exc:  # noqa: BLE001 — the key expires on its own
            logger.warning("scheduler.leadership.release_failed", error=str(exc))
        self.leading = False


async def poll_and_enqueue(arq: ArqRedis) -> int:
    """Mark due posts PUBLISHING and enqueue one ``publish_post_job`` per fan-out row.

    The caller must hold the leader lock. Returns the number of jobs enqueued.
    """
    with _tracer.start_as_current_span("scheduler.poll_and_enqueue") as span:
        async with session_scope() as session:
            use_case = PollDuePostsUseCase(
                SQLAlchemyPostRepository(session), SQLAlchemyPostChannelRepository(session)
            )
            output = await use_case.execute(PollDuePostsInput())

        # Enqueue after the commit, so a job never sees the post before it is
        # PUBLISHING.
        for pc_id in output.post_channel_ids:
            await arq.enqueue_job("publish_post_job", str(pc_id))
        count = len(output.post_channel_ids)
        span.set_attribute("scheduler.enqueued", count)
        if count:
            _enqueued_counter.add(count)
            logger.info("scheduler.tick.enqueued", count=count)
        return count


@dataclass
class SchedulerState:
    """What the scheduled jobs share: leadership, the ARQ client, in-flight work."""

    leadership: Leadership
    arq: ArqRedis
    in_flight: set[asyncio.Task[None]] = field(default_factory=set)


async def _run_protected(
    state: SchedulerState, name: str, work: Callable[[], Awaitable[object]]
) -> None:
    """Run ``work`` if this process leads, logging failures.

    The work runs as its own task, shielded from APScheduler cancelling the
    job on shutdown: a tick cancelled between committing PUBLISHING and
    enqueueing would leave posts that never publish. :func:`stop_scheduler`
    waits for ``in_flight`` instead.
    """
    if not await state.leadership.check():
        return

    async def guarded() -> None:
        try:
            await work()
        except Exception:  # noqa: BLE001 — logged; the next run retries
            logger.exception("scheduler.job.failed", job=name)

    task = asyncio.ensure_future(guarded())
    state.in_flight.add(task)
    task.add_done_callback(state.in_flight.discard)
    await asyncio.shield(task)


async def _tick(state: SchedulerState) -> None:
    """Every 30 seconds: keep leadership, then poll and enqueue if leading."""
    await _run_protected(state, "tick", lambda: poll_and_enqueue(state.arq))


async def _token_refresh(state: SchedulerState) -> None:
    """Every 4 hours (ADR-007): enqueue token refreshes for channels expiring soon."""
    from modules.channels.shared.frameworks.worker import enqueue_due_refreshes

    await _run_protected(state, "token_refresh", lambda: enqueue_due_refreshes(state.arq))


async def _gdpr_purge(state: SchedulerState) -> None:
    """Nightly (ADR-009): enqueue the GDPR hard-delete job once per UTC day."""
    day = datetime.now(UTC).date().isoformat()
    # The job id makes a second enqueue on the same day a no-op.
    await _run_protected(
        state,
        "gdpr_purge",
        lambda: state.arq.enqueue_job("gdpr_purge_job", _job_id=f"gdpr-purge:{day}"),
    )


@dataclass
class SchedulerHandle:
    """A running scheduler and its shared state; pass to :func:`stop_scheduler`."""

    scheduler: AsyncIOScheduler
    state: SchedulerState


def start_scheduler(arq: ArqRedis) -> SchedulerHandle:
    """Start the tick and the daily jobs on an :class:`AsyncIOScheduler`.

    Args:
        arq: ARQ client used to enqueue jobs. Pass the worker's own client
            (``ctx["redis"]``): its default queue is the one the worker reads.

    Returns:
        A handle for :func:`stop_scheduler`.
    """
    state = SchedulerState(leadership=Leadership(SchedulerLeaderLock(get_redis())), arq=arq)
    scheduler = AsyncIOScheduler(timezone="UTC")
    common = {"args": (state,), "max_instances": 1, "coalesce": True, "replace_existing": True}
    scheduler.add_job(
        _tick,
        trigger=IntervalTrigger(seconds=POLL_INTERVAL_SECONDS),
        id="postweave-scheduler-tick",
        name="Publish due posts",
        # Run the first tick now rather than 30s after startup.
        next_run_time=datetime.now(UTC),
        **common,
    )
    scheduler.add_job(
        _token_refresh,
        trigger=CronTrigger(hour=f"*/{TOKEN_REFRESH_EVERY_HOURS}", minute=0),
        id="postweave-token-refresh",
        name="Refresh expiring tokens",
        **common,
    )
    scheduler.add_job(
        _gdpr_purge,
        trigger=CronTrigger(hour=GDPR_PURGE_HOUR_UTC, minute=0),
        id="postweave-gdpr-purge",
        name="Purge data past its grace period",
        **common,
    )
    scheduler.start()
    logger.info("scheduler.started", poll_interval_seconds=POLL_INTERVAL_SECONDS)
    return SchedulerHandle(scheduler=scheduler, state=state)


async def stop_scheduler(handle: SchedulerHandle) -> None:
    """Stop new runs, let in-flight work finish, then release the leader lock."""
    handle.scheduler.shutdown(wait=False)
    # AsyncIOScheduler applies shutdown on the next loop iteration.
    await asyncio.sleep(0)
    if handle.state.in_flight:
        _, pending = await asyncio.wait(handle.state.in_flight, timeout=SHUTDOWN_GRACE_SECONDS)
        if pending:
            logger.warning("scheduler.stop.work_still_running", count=len(pending))
    await handle.state.leadership.release()
    logger.info("scheduler.stopped")
