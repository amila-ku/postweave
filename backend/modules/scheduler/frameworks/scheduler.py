"""APScheduler-driven scheduler — Layer 4 (ADR-005, ADR-007, ADR-009, ADR-012).

Started by the ARQ worker (``core/worker.py`` ``on_startup``) and stopped on
worker shutdown. Every worker process runs one, and the Redis leader lock
makes sure only one of them acts:

* every 30 seconds, :func:`poll_and_enqueue` finds SCHEDULED posts whose
  ``scheduled_at_utc <= now``, marks them PUBLISHING
  (:class:`PollDuePostsUseCase`) and enqueues an ARQ ``publish_post_job`` per
  fan-out row. The same tick records the ``queue.depth`` gauge (ADR-012);
* every 5 minutes, :func:`recover_stranded` re-enqueues fan-out rows left
  PENDING under a PUBLISHING post (an enqueue that failed or never ran);
* every 4 hours, the token refresh pass enqueues ``refresh_token_job`` for
  channels whose tokens expire soon (ADR-007);
* nightly, ``gdpr_purge_job`` is enqueued to hard-delete data past its
  grace period (ADR-009).

Leadership is sticky (see :mod:`core.scheduler_lock`): the leader extends
``scheduler:leader_lock`` on every tick, so the key doubles as the ADR-005
health signal. The job store is in memory, so a run due while no leader was
up (restart, deploy, failover) would be lost: when a process becomes leader it
catches up on the token refresh and GDPR purge, using Redis markers of their
last runs.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from arq.connections import ArqRedis
from opentelemetry.trace import Status, StatusCode
from redis.asyncio import Redis

from core.db import session_scope
from core.redis_client import get_redis
from core.scheduler_lock import SchedulerLeaderLock
from core.telemetry import get_logger, get_meter, get_tracer
from modules.posts.interface_adapters.repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostRepository,
)

from ..use_cases.poll_due_posts import DuePostChannel, PollDuePostsInput, PollDuePostsUseCase
from ..use_cases.recover_stranded_publishes import (
    RecoverStrandedPublishesInput,
    RecoverStrandedPublishesUseCase,
)

logger = get_logger(__name__)
_tracer = get_tracer(__name__)
_meter = get_meter(__name__)
_enqueued_counter = _meter.create_counter(
    "scheduler.publish_jobs.enqueued",
    unit="1",
    description="publish_post_job jobs enqueued by the scheduler.",
)
_enqueue_failed_counter = _meter.create_counter(
    "scheduler.publish_jobs.enqueue_failed",
    unit="1",
    description="publish_post_job enqueues that raised; the sweeper retries them.",
)
_job_failed_counter = _meter.create_counter(
    "scheduler.job.failed",
    unit="1",
    description="Scheduler job runs that raised, by job.",
)
_queue_depth_gauge = _meter.create_gauge(
    "queue.depth",
    unit="1",
    description="Jobs waiting in the ARQ queue (ADR-012).",
)

POLL_INTERVAL_SECONDS = 30
SWEEP_INTERVAL_SECONDS = 300
# Every 4 hours, at fixed UTC hours (00:00, 04:00, ...) so restarts don't delay
# it. Must stay below TikTok's refresh window (TIKTOK_REFRESH_WINDOW_HOURS, 6),
# or 24-hour TikTok tokens can expire between runs (ADR-007).
TOKEN_REFRESH_EVERY_HOURS = 4
GDPR_PURGE_HOUR_UTC = 3
# A cron run that starts late (busy loop, CPU throttling) still runs if it is
# within this window; APScheduler's default of 1s would silently skip it.
CRON_MISFIRE_GRACE_SECONDS = 3600
SHUTDOWN_GRACE_SECONDS = 30

TOKEN_REFRESH_MARKER = "scheduler:token_refresh:last_run"
"""Redis key: epoch seconds of the last token refresh pass."""
GDPR_PURGE_MARKER = "scheduler:gdpr_purge:last_day"
"""Redis key: the UTC date (ISO) the GDPR purge was last enqueued for."""
MARKER_TTL_SECONDS = 3 * 24 * 3600


def publish_job_id(item: DuePostChannel) -> str:
    """Deterministic ARQ job id per ``(post_channel_id, scheduled_at)`` (§7.7).

    ARQ will not enqueue a job whose id is queued, running or has a kept
    result, so the tick and the sweeper can never queue the same row twice.
    """
    when = item.scheduled_at_utc.isoformat() if item.scheduled_at_utc else "unscheduled"
    return f"publish:{item.post_channel_id}:{when}"


class Leadership:
    """Tracks whether this process leads, logging each change of leadership."""

    def __init__(self, lock: SchedulerLeaderLock) -> None:
        """Wrap ``lock``; one instance per process, reused on every tick."""
        self._lock = lock
        self.leading = False
        # Set when this process becomes leader; the tick consumes it to catch
        # up on runs missed while no leader was up.
        self.newly_acquired = False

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
            self.newly_acquired = leading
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


async def _enqueue_publishes(arq: ArqRedis, items: Iterable[DuePostChannel], source: str) -> int:
    """Enqueue one ``publish_post_job`` per row; return how many were enqueued.

    A failing enqueue doesn't stop the others. Rows that fail stay PENDING
    under a PUBLISHING post, are logged by id, and are picked up by
    :func:`recover_stranded`.
    """
    enqueued = 0
    failed: list[DuePostChannel] = []
    for item in items:
        try:
            job = await arq.enqueue_job(
                "publish_post_job", str(item.post_channel_id), _job_id=publish_job_id(item)
            )
        except Exception:  # noqa: BLE001 — logged below; the sweeper retries
            failed.append(item)
            continue
        if job is not None:  # None: a job with this id already exists
            enqueued += 1
    if enqueued:
        _enqueued_counter.add(enqueued, {"source": source})
    if failed:
        _enqueue_failed_counter.add(len(failed), {"source": source})
        logger.error(
            "scheduler.enqueue.failed",
            source=source,
            count=len(failed),
            post_ids=sorted({str(i.post_id) for i in failed}),
            post_channel_ids=[str(i.post_channel_id) for i in failed],
        )
    return enqueued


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
        count = await _enqueue_publishes(arq, output.items, source="tick")
        span.set_attribute("scheduler.enqueued", count)
        if count:
            logger.info("scheduler.tick.enqueued", count=count)
        return count


async def recover_stranded(arq: ArqRedis) -> int:
    """Re-enqueue fan-out rows stuck PENDING under a PUBLISHING post."""
    with _tracer.start_as_current_span("scheduler.recover_stranded") as span:
        async with session_scope() as session:
            use_case = RecoverStrandedPublishesUseCase(SQLAlchemyPostChannelRepository(session))
            output = await use_case.execute(RecoverStrandedPublishesInput())
        count = await _enqueue_publishes(arq, output.items, source="sweeper")
        span.set_attribute("scheduler.enqueued", count)
        if output.items:
            logger.warning(
                "scheduler.sweeper.recovered",
                found=len(output.items),
                enqueued=count,
                post_channel_ids=[str(i.post_channel_id) for i in output.items],
            )
        return count


async def record_queue_depth(arq: ArqRedis) -> int:
    """Record the ARQ queue length as the ``queue.depth`` gauge (ADR-012)."""
    depth = int(await arq.zcard(arq.default_queue_name))
    _queue_depth_gauge.set(depth, {"queue": arq.default_queue_name})
    return depth


@dataclass
class SchedulerState:
    """What the scheduled jobs share: leadership, clients, in-flight work."""

    leadership: Leadership
    arq: ArqRedis
    redis: Redis
    in_flight: set[asyncio.Task[None]] = field(default_factory=set)


async def _run_protected(
    state: SchedulerState, name: str, work: Callable[[], Awaitable[object]]
) -> None:
    """Run ``work`` if this process leads, traced, logging failures.

    The work runs as its own task, shielded from APScheduler cancelling the
    job on shutdown: a tick cancelled between committing PUBLISHING and
    enqueueing would leave posts that never publish. :func:`stop_scheduler`
    waits for ``in_flight`` instead.
    """
    if not await state.leadership.check():
        return

    async def guarded() -> None:
        with _tracer.start_as_current_span(f"scheduler.job.{name}") as span:
            try:
                await work()
            except Exception as exc:  # noqa: BLE001 — logged; the next run retries
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                _job_failed_counter.add(1, {"job": name})
                logger.exception("scheduler.job.failed", job=name)

    task = asyncio.ensure_future(guarded())
    state.in_flight.add(task)
    task.add_done_callback(state.in_flight.discard)
    await asyncio.shield(task)


async def run_token_refresh(state: SchedulerState) -> None:
    """Enqueue token refreshes (ADR-007) and record when this pass ran."""
    from modules.channels.shared.frameworks.worker import enqueue_due_refreshes

    await enqueue_due_refreshes(state.arq)
    now = int(datetime.now(UTC).timestamp())
    await state.redis.set(TOKEN_REFRESH_MARKER, now, ex=MARKER_TTL_SECONDS)


async def run_gdpr_purge(state: SchedulerState) -> None:
    """Enqueue the GDPR purge (ADR-009) unless it was already enqueued today."""
    day = datetime.now(UTC).date().isoformat()
    if await state.redis.get(GDPR_PURGE_MARKER) == day:
        return
    await state.arq.enqueue_job("gdpr_purge_job", _job_id=f"gdpr-purge:{day}")
    await state.redis.set(GDPR_PURGE_MARKER, day, ex=MARKER_TTL_SECONDS)


async def catch_up(state: SchedulerState) -> None:
    """Run the token refresh and GDPR purge if their last runs were missed.

    Called when a process becomes leader. The token refresh runs if its last
    pass is older than its cadence (or unknown); the purge runs if today's
    03:00 UTC run has passed without it.
    """
    now = datetime.now(UTC)
    last = await state.redis.get(TOKEN_REFRESH_MARKER)
    stale_before = now - timedelta(hours=TOKEN_REFRESH_EVERY_HOURS)
    if last is None or datetime.fromtimestamp(int(last), UTC) < stale_before:
        logger.info("scheduler.catch_up.token_refresh", last_run=last)
        await run_token_refresh(state)
    if now.hour >= GDPR_PURGE_HOUR_UTC:
        await run_gdpr_purge(state)


async def _tick(state: SchedulerState) -> None:
    """Every 30 seconds: keep leadership, then poll and enqueue if leading."""

    async def work() -> None:
        try:
            await record_queue_depth(state.arq)
        except Exception as exc:  # noqa: BLE001 — a metric must not block publishing
            logger.warning("scheduler.queue_depth.failed", error=str(exc))
        await poll_and_enqueue(state.arq)

    await _run_protected(state, "tick", work)
    if state.leadership.newly_acquired:
        state.leadership.newly_acquired = False
        await _run_protected(state, "catch_up", lambda: catch_up(state))


async def _sweep(state: SchedulerState) -> None:
    """Every 5 minutes: re-enqueue publish jobs that were lost."""
    await _run_protected(state, "sweeper", lambda: recover_stranded(state.arq))


async def _token_refresh(state: SchedulerState) -> None:
    """Every 4 hours (ADR-007): enqueue token refreshes for channels expiring soon."""
    await _run_protected(state, "token_refresh", lambda: run_token_refresh(state))


async def _gdpr_purge(state: SchedulerState) -> None:
    """Nightly (ADR-009): enqueue the GDPR hard-delete job once per UTC day."""
    await _run_protected(state, "gdpr_purge", lambda: run_gdpr_purge(state))


@dataclass
class SchedulerHandle:
    """A running scheduler and its shared state; pass to :func:`stop_scheduler`."""

    scheduler: AsyncIOScheduler
    state: SchedulerState


def start_scheduler(arq: ArqRedis) -> SchedulerHandle:
    """Start the tick, the sweeper and the periodic jobs on an :class:`AsyncIOScheduler`.

    Args:
        arq: ARQ client used to enqueue jobs. Pass the worker's own client
            (``ctx["redis"]``): its default queue is the one the worker reads.

    Returns:
        A handle for :func:`stop_scheduler`.
    """
    redis = get_redis()
    state = SchedulerState(leadership=Leadership(SchedulerLeaderLock(redis)), arq=arq, redis=redis)
    scheduler = AsyncIOScheduler(timezone=UTC)
    common = {"args": (state,), "max_instances": 1, "coalesce": True}
    cron = {"misfire_grace_time": CRON_MISFIRE_GRACE_SECONDS, **common}
    scheduler.add_job(
        _tick,
        trigger=IntervalTrigger(seconds=POLL_INTERVAL_SECONDS, timezone=UTC),
        id="postweave-scheduler-tick",
        name="Publish due posts",
        # Run the first tick now rather than 30s after startup.
        next_run_time=datetime.now(UTC),
        **common,
    )
    scheduler.add_job(
        _sweep,
        trigger=IntervalTrigger(seconds=SWEEP_INTERVAL_SECONDS, timezone=UTC),
        id="postweave-publish-sweeper",
        name="Re-enqueue lost publish jobs",
        **common,
    )
    # Triggers built here don't inherit the scheduler's timezone: without
    # timezone=UTC they would use the host's local zone.
    scheduler.add_job(
        _token_refresh,
        trigger=CronTrigger(hour=f"*/{TOKEN_REFRESH_EVERY_HOURS}", minute=0, timezone=UTC),
        id="postweave-token-refresh",
        name="Refresh expiring tokens",
        **cron,
    )
    scheduler.add_job(
        _gdpr_purge,
        trigger=CronTrigger(hour=GDPR_PURGE_HOUR_UTC, minute=0, timezone=UTC),
        id="postweave-gdpr-purge",
        name="Purge data past its grace period",
        **cron,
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
