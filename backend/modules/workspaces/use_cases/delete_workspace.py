"""DeleteWorkspaceUseCase — Layer 2 (ADR-009).

Phase 1 scope only soft-deletes the workspace and schedules the hard purge
30 days later; the dedicated GDPR worker (see ``purge_due_deletions.py``)
performs the actual row removal. OAuth token revocation and per-channel
cleanup are layered on as the channels module is built out.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..entities.exceptions import NotAWorkspaceMemberError, WorkspaceNotFoundError
from .ports import WorkspaceMemberRepository, WorkspaceRepository

# Grace period per ADR-009.
DEFAULT_GRACE_PERIOD_DAYS: int = 30


@dataclass
class DeleteWorkspaceInput:
    """Input DTO for :class:`DeleteWorkspaceUseCase`."""

    workspace_id: UUID
    requested_by: UUID
    grace_period_days: int = DEFAULT_GRACE_PERIOD_DAYS


@dataclass
class DeleteWorkspaceOutput:
    """Output DTO returned by :class:`DeleteWorkspaceUseCase`."""

    workspace_id: UUID
    deleted_at: datetime
    deletion_scheduled_at: datetime


class DeleteWorkspaceUseCase:
    """Soft-delete a workspace and schedule its hard purge.

    Only the workspace OWNER may invoke this. The use case persists the
    soft-delete markers and returns the scheduled hard-delete timestamp.
    """

    def __init__(
        self,
        workspace_repo: WorkspaceRepository,
        member_repo: WorkspaceMemberRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._workspace_repo = workspace_repo
        self._member_repo = member_repo

    async def execute(self, input_dto: DeleteWorkspaceInput) -> DeleteWorkspaceOutput:
        """Run the delete-workspace flow.

        Raises:
            WorkspaceNotFoundError: Workspace missing or already deleted.
            NotAWorkspaceMemberError: Caller is not the OWNER.
        """
        workspace = await self._workspace_repo.get_by_id(input_dto.workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace {input_dto.workspace_id} not found")

        membership = await self._member_repo.get(input_dto.workspace_id, input_dto.requested_by)
        if membership is None or not membership.is_owner:
            raise NotAWorkspaceMemberError("Only the workspace owner can delete the workspace")

        workspace.schedule_deletion(grace_period_days=input_dto.grace_period_days)
        await self._workspace_repo.save(workspace)

        assert workspace.deleted_at is not None
        assert workspace.deletion_scheduled_at is not None
        return DeleteWorkspaceOutput(
            workspace_id=workspace.id,
            deleted_at=workspace.deleted_at,
            deletion_scheduled_at=workspace.deletion_scheduled_at,
        )
