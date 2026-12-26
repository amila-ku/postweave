"""UpdateWorkspaceUseCase — Layer 2.

Changes the active workspace's name and/or default timezone. Owner only.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import OnlyOwnerCanUpdateError
from .get_current_workspace import CurrentWorkspaceOutput, load_membership
from .ports import WorkspaceMemberRepository, WorkspaceRepository


@dataclass
class UpdateWorkspaceInput:
    """Input DTO for :class:`UpdateWorkspaceUseCase`. ``None`` = leave unchanged."""

    workspace_id: UUID | None
    requested_by: UUID
    name: str | None = None
    default_timezone: str | None = None


class UpdateWorkspaceUseCase:
    """Update workspace settings on behalf of its owner."""

    def __init__(
        self, workspace_repo: WorkspaceRepository, member_repo: WorkspaceMemberRepository
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._workspace_repo = workspace_repo
        self._member_repo = member_repo

    async def execute(self, input_dto: UpdateWorkspaceInput) -> CurrentWorkspaceOutput:
        """Apply the change and persist it.

        Raises:
            WorkspaceNotFoundError: No active workspace.
            NotAWorkspaceMemberError: The caller is not a member.
            OnlyOwnerCanUpdateError: The caller is a member but not the owner.
            InvalidWorkspaceSettingsError: Bad name or timezone.
        """
        current = await load_membership(
            self._workspace_repo,
            self._member_repo,
            input_dto.workspace_id,
            input_dto.requested_by,
        )
        if current.role != "OWNER":
            raise OnlyOwnerCanUpdateError("Only the workspace owner can change its settings")

        workspace = current.workspace
        # Validate on the entity, then write only the fields the caller sent,
        # so a concurrent change to the other field isn't overwritten.
        workspace.update_settings(name=input_dto.name, default_timezone=input_dto.default_timezone)
        await self._workspace_repo.update_settings(
            workspace.id,
            name=workspace.name if input_dto.name is not None else None,
            default_timezone=(
                workspace.default_timezone if input_dto.default_timezone is not None else None
            ),
        )
        return current
