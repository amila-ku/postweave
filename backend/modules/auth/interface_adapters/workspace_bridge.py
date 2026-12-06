"""Concrete :class:`WorkspaceCreationPort` adapter — Layer 3.

Forwards the auth ``SignUpUseCase`` over to the workspaces module's
``CreateWorkspaceUseCase``. The cross-module composition lives here so the
dependency direction stays one-way (auth → workspaces) and Layer 2 of either
module never imports across modules.
"""

from __future__ import annotations

from modules.workspaces.use_cases.create_workspace import (
    CreateWorkspaceInput,
    CreateWorkspaceUseCase,
)

from ..use_cases.ports import (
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
