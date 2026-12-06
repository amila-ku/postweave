"""ARQ worker bootstrap.

Run with: `arq core.worker.WorkerSettings`

Job handlers live inside each module's `frameworks/worker.py` and are
registered here. The handlers are thin glue — they instantiate use cases
with concrete adapters (DI) and call `execute()`.

ADR-012: each worker emits a heartbeat to Redis every 60s.
"""

from __future__ import annotations

import asyncio
from typing import Any

from arq.connections import RedisSettings

from core.config import settings
from core.redis_client import get_redis
from core.telemetry import get_logger, init_telemetry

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


async def on_startup(ctx: dict[str, Any]) -> None:
    """ARQ worker startup hook."""
    global _heartbeat_task
    init_telemetry()
    worker_id = str(id(ctx))
    _heartbeat_task = asyncio.create_task(_heartbeat_loop(worker_id))
    logger.info("worker.started", worker_id=worker_id)


async def on_shutdown(ctx: dict[str, Any]) -> None:
    """ARQ worker shutdown hook."""
    global _heartbeat_task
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
