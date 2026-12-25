"""GetCurrentWorkspaceUseCase — Layer 2.

Returns the caller's active workspace (from the signed JWT claim) together
with the caller's role in it, for the workspace settings page.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import NotAWorkspaceMemberError, WorkspaceNotFoundError
from ..entities.workspace import Workspace
from ..entities.workspace_member import WorkspaceRole
from .ports import WorkspaceMemberRepository, WorkspaceRepository


@dataclass
class GetCurrentWorkspaceInput:
    """Input DTO for :class:`GetCurrentWorkspaceUseCase`."""

    workspace_id: UUID | None
    user_id: UUID


@dataclass
class CurrentWorkspaceOutput:
    """A workspace plus the caller's role in it."""

    workspace: Workspace
    role: WorkspaceRole


async def load_membership(
    workspace_repo: WorkspaceRepository,
    member_repo: WorkspaceMemberRepository,
    workspace_id: UUID | None,
    user_id: UUID,
) -> CurrentWorkspaceOutput:
    """Load an active workspace and the caller's membership of it.

    Raises:
        WorkspaceNotFoundError: No active workspace, or it was deleted.
        NotAWorkspaceMemberError: The caller is not a member.
    """
    workspace = await workspace_repo.get_by_id(workspace_id) if workspace_id else None
    if workspace is None or workspace.is_deleted:
        raise WorkspaceNotFoundError("No active workspace for this session")
    membership = await member_repo.get(workspace.id, user_id)
    if membership is None:
        raise NotAWorkspaceMemberError("You are not a member of this workspace")
    return CurrentWorkspaceOutput(workspace=workspace, role=membership.role)


class GetCurrentWorkspaceUseCase:
    """Return the active workspace and the caller's role."""

    def __init__(
        self, workspace_repo: WorkspaceRepository, member_repo: WorkspaceMemberRepository
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._workspace_repo = workspace_repo
        self._member_repo = member_repo

    async def execute(self, input_dto: GetCurrentWorkspaceInput) -> CurrentWorkspaceOutput:
        """Load the workspace; see :func:`load_membership` for errors."""
        return await load_membership(
            self._workspace_repo, self._member_repo, input_dto.workspace_id, input_dto.user_id
        )
