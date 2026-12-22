"""Concrete workspace adapters for the auth module — Layer 3.

Forwards the auth ``SignUpUseCase`` over to the workspaces module's
``CreateWorkspaceUseCase``. The cross-module composition lives here so the
dependency direction stays one-way (auth → workspaces) and Layer 2 of either
module never imports across modules.
"""

from __future__ import annotations

from uuid import UUID

from modules.workspaces.use_cases.create_workspace import (
    CreateWorkspaceInput,
    CreateWorkspaceUseCase,
)
from modules.workspaces.use_cases.ports import WorkspaceMemberRepository

from ..use_cases.ports import (
    WorkspaceAccessPort,
    WorkspaceCreationPort,
    WorkspaceCreationRequest,
    WorkspaceCreationResult,
)


class WorkspaceCreationBridge(WorkspaceCreationPort):
    """Forward sign-up workspace creation to ``CreateWorkspaceUseCase``."""

    def __init__(self, create_workspace_use_case: CreateWorkspaceUseCase) -> None:
        """Wire the bridge with the workspaces module's use case."""
        self._create_workspace = create_workspace_use_case

    async def create_default_workspace(
        self, request: WorkspaceCreationRequest
    ) -> WorkspaceCreationResult:
        """Create the user's initial workspace and return its identity."""
        output = await self._create_workspace.execute(
            CreateWorkspaceInput(
                name=request.name,
                owner_id=request.owner_id,
                default_timezone=request.default_timezone,
            )
        )
        return WorkspaceCreationResult(
            workspace_id=output.workspace_id,
            name=output.name,
            slug=output.slug,
        )


class WorkspaceAccessBridge(WorkspaceAccessPort):
    """Answer login/refresh membership questions from the workspaces module."""

    def __init__(self, member_repo: WorkspaceMemberRepository) -> None:
        """Wire the bridge with the workspaces module's membership repository."""
        self._member_repo = member_repo

    async def default_workspace_id(self, user_id: UUID) -> UUID | None:
        """Return the user's oldest non-deleted workspace, or ``None``."""
        memberships = await self._member_repo.list_active_by_user(user_id)
        return memberships[0].workspace_id if memberships else None

    async def is_member(self, user_id: UUID, workspace_id: UUID) -> bool:
        """Return ``True`` if the user belongs to the non-deleted workspace."""
        memberships = await self._member_repo.list_active_by_user(user_id)
        return any(m.workspace_id == workspace_id for m in memberships)
