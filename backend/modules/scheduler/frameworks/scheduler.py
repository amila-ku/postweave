"""APScheduler-driven poller — Layer 4 (ADR-005).

Every 30 seconds:

1. Try to acquire the Redis leader lock (only one instance proceeds).
2. Run :class:`PollDuePostsUseCase` to find SCHEDULED posts whose
   ``scheduled_at_utc <= now`` and mark them PUBLISHING.
3. Enqueue an ARQ ``publish_post_job`` per fan-out row.

Run this from a dedicated process (or the FastAPI lifespan) — call
:func:`start_scheduler` once and hold the returned scheduler instance for
the duration of the process.
"""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from arq.connections import ArqRedis, create_pool

from core.db import session_scope
from core.redis_client import get_redis
from core.scheduler_lock import SchedulerLeaderLock
from core.telemetry import get_logger
from core.worker import WorkerSettings
from modules.posts.interface_adapters.repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostRepository,
)

from ..use_cases.poll_due_posts import PollDuePostsInput, PollDuePostsUseCase

logger = get_logger(__name__)

POLL_INTERVAL_SECONDS = 30


_arq_pool: ArqRedis | None = None


async def _get_arq_pool() -> ArqRedis:
    """Return a lazily-initialised ARQ connection pool."""
    global _arq_pool
    if _arq_pool is None:
        _arq_pool = await create_pool(WorkerSettings.redis_settings)
    return _arq_pool


async def _tick() -> None:
    """One scheduler tick — leader-elect, poll, enqueue."""
    redis = get_redis()
    lock = SchedulerLeaderLock(redis)
    async with lock.held() as is_leader:
        if not is_leader:
            return
        logger.debug("scheduler.tick.leader_acquired")

        async with session_scope() as session:
            post_repo = SQLAlchemyPostRepository(session)
            pc_repo = SQLAlchemyPostChannelRepository(session)
            use_case = PollDuePostsUseCase(post_repo, pc_repo)
            output = await use_case.execute(PollDuePostsInput())

        if not output.post_channel_ids:
            return

        pool = await _get_arq_pool()
        for pc_id in output.post_channel_ids:
            await pool.enqueue_job(
                "publish_post_job",
                str(pc_id),
                _queue_name=WorkerSettings.queue_name,
            )
        logger.info(
            "scheduler.tick.enqueued",
            count=len(output.post_channel_ids),
        )


def start_scheduler() -> AsyncIOScheduler:
    """Build and start an :class:`AsyncIOScheduler` running :func:`_tick` every 30s.

    Returns:
        The started scheduler. Caller is responsible for ``scheduler.shutdown()``
        on application shutdown.
    """
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        _tick,
        trigger=IntervalTrigger(seconds=POLL_INTERVAL_SECONDS),
        id="postweave-scheduler-tick",
        name="Postweave scheduler tick",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("scheduler.started", poll_interval_seconds=POLL_INTERVAL_SECONDS)
    return scheduler
