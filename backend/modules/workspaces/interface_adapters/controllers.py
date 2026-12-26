"""Controllers — Layer 3.

Translate HTTP request payloads into use-case input DTOs and call the
use case. Routers (Layer 4) call these and pass the result to a Presenter.
"""

from __future__ import annotations

from uuid import UUID

from ..use_cases.create_workspace import (
    CreateWorkspaceInput,
    CreateWorkspaceOutput,
    CreateWorkspaceUseCase,
)
from ..use_cases.delete_workspace import (
    DeleteWorkspaceInput,
    DeleteWorkspaceOutput,
    DeleteWorkspaceUseCase,
)
from ..use_cases.get_current_workspace import (
    CurrentWorkspaceOutput,
    GetCurrentWorkspaceInput,
    GetCurrentWorkspaceUseCase,
)
from ..use_cases.get_my_workspaces import (
    GetMyWorkspacesInput,
    GetMyWorkspacesOutput,
    GetMyWorkspacesUseCase,
)
from ..use_cases.update_workspace import UpdateWorkspaceInput, UpdateWorkspaceUseCase


class CreateWorkspaceController:
    """Bridge HTTP ``POST /workspaces`` to :class:`CreateWorkspaceUseCase`."""

    def __init__(self, use_case: CreateWorkspaceUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self, *, owner_id: UUID, name: str, default_timezone: str = "UTC"
    ) -> CreateWorkspaceOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            CreateWorkspaceInput(
                name=name,
                owner_id=owner_id,
                default_timezone=default_timezone,
            )
        )


class GetMyWorkspacesController:
    """Bridge HTTP ``GET /workspaces/me`` to :class:`GetMyWorkspacesUseCase`."""

    def __init__(self, use_case: GetMyWorkspacesUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, user_id: UUID) -> GetMyWorkspacesOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(GetMyWorkspacesInput(user_id=user_id))


class DeleteWorkspaceController:
    """Bridge HTTP ``DELETE /workspaces/{id}`` to :class:`DeleteWorkspaceUseCase`."""

    def __init__(self, use_case: DeleteWorkspaceUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, workspace_id: UUID, requested_by: UUID) -> DeleteWorkspaceOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            DeleteWorkspaceInput(workspace_id=workspace_id, requested_by=requested_by)
        )


class GetCurrentWorkspaceController:
    """Bridge ``GET /workspaces/current`` to :class:`GetCurrentWorkspaceUseCase`."""

    def __init__(self, use_case: GetCurrentWorkspaceUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, workspace_id: UUID | None, user_id: UUID) -> CurrentWorkspaceOutput:
        """Run the use case."""
        return await self._use_case.execute(
            GetCurrentWorkspaceInput(workspace_id=workspace_id, user_id=user_id)
        )


class UpdateWorkspaceController:
    """Bridge ``PATCH /workspaces/current`` to :class:`UpdateWorkspaceUseCase`."""

    def __init__(self, use_case: UpdateWorkspaceUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        workspace_id: UUID | None,
        requested_by: UUID,
        name: str | None,
        default_timezone: str | None,
    ) -> CurrentWorkspaceOutput:
        """Run the use case."""
        return await self._use_case.execute(
            UpdateWorkspaceInput(
                workspace_id=workspace_id,
                requested_by=requested_by,
                name=name,
                default_timezone=default_timezone,
            )
        )
