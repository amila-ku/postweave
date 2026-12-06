"""PurgeDueDeletionsUseCase — Layer 2 (ADR-009).

Driven by the daily GDPR purge cron job. Finds workspaces whose
``deletion_scheduled_at`` has elapsed and hard-deletes them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from .ports import WorkspaceMemberRepository, WorkspaceRepository


@dataclass
class PurgeDueDeletionsInput:
    """Input DTO for :class:`PurgeDueDeletionsUseCase`.

    ``now`` is injectable to keep the use case deterministic in tests; if
    ``None`` the use case substitutes :func:`datetime.now(UTC)`.
    """

    now: datetime | None = None


@dataclass
class PurgeDueDeletionsOutput:
    """Output DTO returned by :class:`PurgeDueDeletionsUseCase`."""

    purged_workspace_ids: list[UUID] = field(default_factory=list)

    @property
    def purged_count(self) -> int:
        """Number of workspaces purged in this run."""
        return len(self.purged_workspace_ids)


class PurgeDueDeletionsUseCase:
    """Hard-delete workspaces whose deletion grace period has elapsed."""

    def __init__(
        self,
        workspace_repo: WorkspaceRepository,
        member_repo: WorkspaceMemberRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._workspace_repo = workspace_repo
        self._member_repo = member_repo

    async def execute(
        self, input_dto: PurgeDueDeletionsInput | None = None
    ) -> PurgeDueDeletionsOutput:
        """Iterate due workspaces and hard-delete them.

        Memberships are removed first so foreign-key cascades behave the
        same on databases without ``ON DELETE CASCADE`` enforcement.
        """
        input_dto = input_dto or PurgeDueDeletionsInput()
        now = input_dto.now or datetime.now(UTC)

        due = await self._workspace_repo.list_due_for_hard_delete(now=now)
        purged: list[UUID] = []
        for workspace in due:
            await self._member_repo.delete_for_workspace(workspace.id)
            await self._workspace_repo.hard_delete(workspace.id)
            purged.append(workspace.id)
        return PurgeDueDeletionsOutput(purged_workspace_ids=purged)
