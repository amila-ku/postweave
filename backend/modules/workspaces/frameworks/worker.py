"""ARQ worker handler for the workspaces module — Layer 4.

Registered in ``core/worker.py`` as ``gdpr_purge_job``. Wakes daily,
finds workspaces whose 30-day grace period has elapsed, and hard-deletes
them via :class:`PurgeDueDeletionsUseCase`.
"""

from __future__ import annotations

from typing import Any

from core.db import session_scope
from core.telemetry import get_logger, get_tracer

from ..interface_adapters.repositories import (
    SQLAlchemyWorkspaceMemberRepository,
    SQLAlchemyWorkspaceRepository,
)
from ..use_cases.purge_due_deletions import (
    PurgeDueDeletionsInput,
    PurgeDueDeletionsUseCase,
)

logger = get_logger(__name__)
_tracer = get_tracer(__name__)


async def handle_gdpr_purge(ctx: dict[str, Any], *_args: Any) -> dict[str, Any]:
    """ARQ entrypoint for the daily GDPR purge job (ADR-009).

    Wired from ``core/worker.py``. Builds a fresh DB session, instantiates
    the use case with concrete adapters, and runs it. Extra positional
    ARQ arguments are accepted (and ignored) so the same handler can be
    enqueued ad-hoc or via cron.

    Args:
        ctx: ARQ context dict (unused here, kept for signature compatibility).
        *_args: Any extra positional args ARQ passes — ignored.

    Returns:
        Dict with ``purged_count`` and ``purged_workspace_ids``.
    """
    del ctx  # ARQ context not needed
    with _tracer.start_as_current_span("workspaces.purge_due_deletions"):
        async with session_scope() as session:
            workspace_repo = SQLAlchemyWorkspaceRepository(session)
            member_repo = SQLAlchemyWorkspaceMemberRepository(session)
            use_case = PurgeDueDeletionsUseCase(workspace_repo, member_repo)
            output = await use_case.execute(PurgeDueDeletionsInput())
        logger.info(
            "workspaces.gdpr_purge.completed",
            purged_count=output.purged_count,
        )
        return {
            "purged_count": output.purged_count,
            "purged_workspace_ids": [str(w) for w in output.purged_workspace_ids],
        }
