"""ARQ worker handlers for the channels module — Layer 4.

* :func:`handle_refresh_channel_token` — wired from ``core/worker.py``;
  runs :class:`RefreshChannelTokenUseCase` for a single channel.
* :func:`enqueue_due_refreshes` — run every 4 hours by the scheduler (ADR-007);
  enqueues a refresh job for every channel whose ``token_expires_at`` falls
  inside the platform refresh window (7 days for IG/FB/Twitter,
  ``TIKTOK_REFRESH_WINDOW_HOURS`` for TikTok).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from arq.connections import ArqRedis

from core.db import session_scope
from core.telemetry import get_logger, get_tracer

from ..entities.channel import Platform
from ..interface_adapters.factory import OAuthDispatcher
from ..interface_adapters.repositories import SQLAlchemyChannelRepository
from ..use_cases.refresh_channel_token import (
    RefreshChannelTokenInput,
    RefreshChannelTokenUseCase,
)

logger = get_logger(__name__)
tracer = get_tracer(__name__)

REFRESH_WINDOW_DAYS = 7
"""Default refresh window for IG/FB/Twitter (ADR-007)."""

TIKTOK_REFRESH_WINDOW_HOURS = 6
"""TikTok-specific refresh window — 24h token life forces aggressive refresh.

Wider than the scheduler's 4-hour refresh cadence (ADR-007), so every token is
picked up by a run at least 2 hours before it expires. With a window equal to
the cadence, a token expiring just after one run would only be caught by the
next run moments before expiry.
"""


async def handle_refresh_channel_token(ctx: dict[str, Any], channel_id: str) -> dict[str, Any]:
    """ARQ handler: refresh tokens for a single channel.

    Args:
        ctx: ARQ context (unused — sessions are scoped per-call).
        channel_id: UUID string of the channel to refresh.

    Returns:
        A dict describing the outcome (suitable for ARQ result logging).
    """
    cid = UUID(channel_id)
    with tracer.start_as_current_span("channels.refresh_token") as span:
        span.set_attribute("channel.id", channel_id)
        async with session_scope() as session, httpx.AsyncClient(timeout=30) as http:
            channel_repo = SQLAlchemyChannelRepository(session)
            channel = await channel_repo.get_by_id_including_deleted(cid)
            if channel is None:
                logger.warning("channels.refresh.not_found", channel_id=channel_id)
                return {"channel_id": channel_id, "refreshed": False, "reason": "not_found"}

            dispatcher = OAuthDispatcher(http_client=http)
            oauth_port = dispatcher.for_channel(channel)
            use_case = RefreshChannelTokenUseCase(channel_repo=channel_repo, oauth_port=oauth_port)
            output = await use_case.execute(RefreshChannelTokenInput(channel_id=cid))

            logger.info(
                "channels.refresh.done",
                channel_id=channel_id,
                platform=channel.platform,
                refreshed=output.refreshed,
                needs_reconnect=output.needs_reconnect,
            )
            return {
                "channel_id": channel_id,
                "platform": channel.platform,
                "refreshed": output.refreshed,
                "needs_reconnect": output.needs_reconnect,
                "error": output.error,
            }


async def enqueue_due_refreshes(arq: ArqRedis) -> dict[str, int]:
    """Every 4 hours: enqueue refresh jobs for channels with expiring tokens.

    Two passes — the non-TikTok pass uses the 7-day window; the TikTok pass
    uses ``TIKTOK_REFRESH_WINDOW_HOURS`` (ADR-007).

    Args:
        arq: The worker's ARQ client (the scheduler passes ``ctx["redis"]``).

    Returns:
        ``{"enqueued_default": N, "enqueued_tiktok": M}`` for observability.
    """
    now = datetime.now(UTC)
    default_before = now + timedelta(days=REFRESH_WINDOW_DAYS)
    tiktok_before = now + timedelta(hours=TIKTOK_REFRESH_WINDOW_HOURS)
    default_platforms: tuple[Platform, ...] = ("instagram", "facebook", "twitter")
    tiktok_platforms: tuple[Platform, ...] = ("tiktok",)

    enqueued_default = 0
    enqueued_tiktok = 0

    async with session_scope() as session:
        repo = SQLAlchemyChannelRepository(session)

        default_due = await repo.list_expiring_soon(
            before=default_before, platforms=default_platforms
        )
        for channel in default_due:
            await arq.enqueue_job("refresh_token_job", str(channel.id))
            enqueued_default += 1

        tiktok_due = await repo.list_expiring_soon(before=tiktok_before, platforms=tiktok_platforms)
        for channel in tiktok_due:
            await arq.enqueue_job("refresh_token_job", str(channel.id))
            enqueued_tiktok += 1

    logger.info(
        "channels.refresh.cron.enqueued",
        enqueued_default=enqueued_default,
        enqueued_tiktok=enqueued_tiktok,
    )
    return {
        "enqueued_default": enqueued_default,
        "enqueued_tiktok": enqueued_tiktok,
    }
