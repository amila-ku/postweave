"""ARQ job handler for the scheduler module — Layer 4.

``core.worker.publish_post_job`` calls into :func:`handle_publish_post_channel`
which:

1. Parses the ``post_channel_id``.
2. Opens a fresh DB session via :func:`core.db.session_scope`.
3. Wires :class:`PublishPostChannelUseCase` with concrete adapters.
4. Runs the use case and returns a small JSON-serialisable dict for the
   ARQ result store.
5. If the use case asks for a retry, raises :class:`arq.Retry` after the
   session has committed, so ARQ re-runs the same job (same job id) after
   ``retry_after`` plus jitter (CLAUDE.md §8.6).
"""

from __future__ import annotations

import random
from typing import Any
from uuid import UUID

import httpx
from arq import Retry

from core.db import session_scope
from core.telemetry import get_logger
from modules.posts.interface_adapters.repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostRepository,
)

from ..interface_adapters.factory import ChannelPublisherFactory
from ..interface_adapters.platform_lookup import SQLAlchemyChannelPlatformLookup
from ..use_cases.publish_post_channel import (
    PublishPostChannelInput,
    PublishPostChannelUseCase,
)

logger = get_logger(__name__)

RETRY_JITTER_MAX_SECONDS = 10
"""Upper bound of the random delay added to ``retry_after`` (§8.6)."""


async def handle_publish_post_channel(ctx: dict[str, Any], post_channel_id: str) -> dict[str, Any]:
    """ARQ-side entry point for publishing a single ``post_channels`` row.

    Args:
        ctx: ARQ job context; ``job_try`` is the 1-based attempt number.
        post_channel_id: Stringified UUID of the row to publish.

    Returns:
        A small dict suitable for ARQ's result store.
    """
    try:
        pc_id = UUID(post_channel_id)
    except ValueError as exc:
        logger.warning(
            "scheduler.worker.invalid_post_channel_id",
            value=post_channel_id,
            error=str(exc),
        )
        return {"success": False, "error": f"invalid post_channel_id: {exc}"}

    async with session_scope() as session, httpx.AsyncClient(timeout=30) as http:
        post_repo = SQLAlchemyPostRepository(session)
        pc_repo = SQLAlchemyPostChannelRepository(session)
        lookup = SQLAlchemyChannelPlatformLookup(session)
        factory = ChannelPublisherFactory(session=session, http_client=http)
        use_case = PublishPostChannelUseCase(post_repo, pc_repo, factory, lookup)
        output = await use_case.execute(
            PublishPostChannelInput(post_channel_id=pc_id, attempt=int(ctx.get("job_try", 1)))
        )

    logger.info(
        "scheduler.worker.publish_complete",
        post_channel_id=str(output.post_channel_id),
        status=output.status.value,
        success=output.success,
        retry_after=output.retry_after,
        will_retry=output.will_retry,
    )
    if output.will_retry and output.retry_after:
        # Raised outside session_scope, so the PENDING row is already committed.
        jitter = random.uniform(0, RETRY_JITTER_MAX_SECONDS)  # noqa: S311 — not security
        raise Retry(defer=output.retry_after + jitter)
    return {
        "post_channel_id": str(output.post_channel_id),
        "status": output.status.value,
        "success": output.success,
        "retry_after": output.retry_after,
        "error": output.error,
    }
