"""ARQ worker bootstrap.

Run with: `arq core.worker.WorkerSettings`

Job handlers live inside each module's `frameworks/worker.py` and are
registered here. The handlers are thin glue — they instantiate use cases
with concrete adapters (DI) and call `execute()`.

ADR-012: each worker emits a heartbeat to Redis every 60s.

The worker also runs the scheduler (ADR-005): ``on_startup`` starts the
30-second due-post poller, the publish sweeper, the 4-hourly token refresh and
the nightly GDPR purge, guarded by the Redis leader lock so several workers
are safe; ``on_shutdown`` stops it and releases the lock.
"""

from __future__ import annotations

import asyncio
import os
import socket
from typing import TYPE_CHECKING, Any

from arq.connections import RedisSettings

from core.config import settings
from core.redis_client import get_redis
from core.telemetry import get_logger, init_telemetry

if TYPE_CHECKING:
    from modules.scheduler.frameworks.scheduler import SchedulerHandle

logger = get_logger(__name__)


# ---- Job imports — lazy to avoid heavy startup imports if not needed --------


async def publish_post_job(ctx: dict[str, Any], post_channel_id: str) -> dict[str, Any]:
    """ARQ job: publish a single PostChannel row.

    Imported lazily so cycles between modules are avoided. The handler
    creates a fresh DB session, wires the use case, and runs it.
    """
    from modules.scheduler.frameworks.worker import handle_publish_post_channel

    return await handle_publish_post_channel(ctx, post_channel_id)


async def refresh_token_job(ctx: dict[str, Any], channel_id: str) -> dict[str, Any]:
    """ARQ job: refresh OAuth tokens for a single channel (ADR-007)."""
    from modules.channels.shared.frameworks.worker import handle_refresh_channel_token

    return await handle_refresh_channel_token(ctx, channel_id)


async def gdpr_purge_job(ctx: dict[str, Any]) -> dict[str, Any]:
    """ARQ cron job: hard-delete rows past their deletion_scheduled_at (ADR-009)."""
    from modules.workspaces.frameworks.worker import handle_gdpr_purge

    return await handle_gdpr_purge(ctx)


# ---- Heartbeat (ADR-012) -----------------------------------------------------


async def _heartbeat_loop(worker_id: str) -> None:
    """Emit a Redis heartbeat every 60s with TTL=120s."""
    redis = get_redis()
    key = f"worker:heartbeat:{worker_id}"
    while True:
        try:
            await redis.set(key, "1", ex=120)
        except Exception as exc:  # noqa: BLE001
            logger.warning("worker.heartbeat.failed", error=str(exc))
        await asyncio.sleep(60)


_heartbeat_task: asyncio.Task[Any] | None = None
_scheduler: SchedulerHandle | None = None


def _worker_id() -> str:
    """Return an id unique across hosts and processes, for the heartbeat key."""
    return f"{socket.gethostname()}:{os.getpid()}"


async def on_startup(ctx: dict[str, Any]) -> None:
    """ARQ worker startup hook: telemetry, heartbeat (ADR-012) and scheduler (ADR-005)."""
    global _heartbeat_task, _scheduler
    init_telemetry()
    # Jobs and the scheduler use the ORM; without every model imported,
    # foreign keys such as posts.workspace_id can't be resolved.
    from core.orm_registry import import_all_models

    import_all_models()
    worker_id = _worker_id()
    _heartbeat_task = asyncio.create_task(_heartbeat_loop(worker_id))

    # Imported lazily, like the job handlers above, to keep this module free of
    # import cycles with the feature modules.
    from modules.scheduler.frameworks.scheduler import start_scheduler

    # ctx["redis"] queues jobs on this worker's queue by default.
    _scheduler = start_scheduler(ctx["redis"])
    logger.info("worker.started", worker_id=worker_id)


async def on_shutdown(ctx: dict[str, Any]) -> None:
    """ARQ worker shutdown hook: stop the scheduler, then the heartbeat."""
    global _heartbeat_task, _scheduler
    if _scheduler is not None:
        from modules.scheduler.frameworks.scheduler import stop_scheduler

        await stop_scheduler(_scheduler)
        _scheduler = None
    if _heartbeat_task is not None:
        _heartbeat_task.cancel()
        _heartbeat_task = None
    logger.info("worker.stopped")


class WorkerSettings:
    """ARQ WorkerSettings — entrypoint for the arq runner."""

    functions = [publish_post_job, refresh_token_job, gdpr_purge_job]
    on_startup = on_startup
    on_shutdown = on_shutdown
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = 20
    job_timeout = 300
    keep_result = 3600
    queue_name = "postweave:jobs"
