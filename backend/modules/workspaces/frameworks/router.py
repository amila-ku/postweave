"""FastAPI router for the workspaces module — Layer 4.

Thin glue. Validates input, calls the controller, returns the presenter's
response wrapped in the shared ``{data, meta}`` envelope.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

from ..interface_adapters.controllers import (
    CreateWorkspaceController,
    DeleteWorkspaceController,
    GetCurrentWorkspaceController,
    GetMyWorkspacesController,
    UpdateWorkspaceController,
)
from ..interface_adapters.presenters import WorkspacePresenter
from ..use_cases.create_workspace import CreateWorkspaceUseCase
from ..use_cases.delete_workspace import DeleteWorkspaceUseCase
from ..use_cases.get_current_workspace import GetCurrentWorkspaceUseCase
from ..use_cases.get_my_workspaces import GetMyWorkspacesUseCase
from ..use_cases.update_workspace import UpdateWorkspaceUseCase
from .dependencies import (
    get_create_workspace_use_case,
    get_delete_workspace_use_case,
    get_get_current_workspace_use_case,
    get_get_my_workspaces_use_case,
    get_update_workspace_use_case,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class CreateWorkspaceRequest(BaseModel):
    """Body for ``POST /workspaces``."""

    name: str = Field(min_length=1, max_length=120)
    default_timezone: str = Field(default="UTC", max_length=64)


class UpdateWorkspaceRequest(BaseModel):
    """Body for ``PATCH /workspaces/current``. Omitted fields stay unchanged."""

    name: str | None = Field(default=None, max_length=120)
    default_timezone: str | None = Field(default=None, max_length=64)


@router.get("/current", status_code=status.HTTP_200_OK)
async def get_current_workspace(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[GetCurrentWorkspaceUseCase, Depends(get_get_current_workspace_use_case)],
) -> dict[str, Any]:
    """Return the active workspace (from the token) and the caller's role in it."""
    output = await GetCurrentWorkspaceController(use_case).handle(
        workspace_id=current_user.workspace_id, user_id=current_user.user_id
    )
    return envelope(WorkspacePresenter.current(output).model_dump(mode="json"))


@router.patch("/current", status_code=status.HTTP_200_OK)
async def update_current_workspace(
    body: UpdateWorkspaceRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[UpdateWorkspaceUseCase, Depends(get_update_workspace_use_case)],
) -> dict[str, Any]:
    """Change the active workspace's name and/or default timezone (owner only)."""
    output = await UpdateWorkspaceController(use_case).handle(
        workspace_id=current_user.workspace_id,
        requested_by=current_user.user_id,
        name=body.name,
        default_timezone=body.default_timezone,
    )
    return envelope(WorkspacePresenter.current(output).model_dump(mode="json"))


@router.get("/me", status_code=status.HTTP_200_OK)
async def list_my_workspaces(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[GetMyWorkspacesUseCase, Depends(get_get_my_workspaces_use_case)],
) -> dict:
    """Return the active workspaces the caller belongs to."""
    controller = GetMyWorkspacesController(use_case)
    output = await controller.handle(user_id=current_user.user_id)
    return envelope(WorkspacePresenter.listing(output).model_dump(mode="json"))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workspace(
    body: CreateWorkspaceRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[CreateWorkspaceUseCase, Depends(get_create_workspace_use_case)],
) -> dict:
    """Create a new workspace owned by the caller."""
    controller = CreateWorkspaceController(use_case)
    output = await controller.handle(
        owner_id=current_user.user_id,
        name=body.name,
        default_timezone=body.default_timezone,
    )
    return envelope(WorkspacePresenter.created(output).model_dump(mode="json"))


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[DeleteWorkspaceUseCase, Depends(get_delete_workspace_use_case)],
) -> Response:
    """Soft-delete the workspace and schedule its hard purge (ADR-009)."""
    controller = DeleteWorkspaceController(use_case)
    await controller.handle(workspace_id=workspace_id, requested_by=current_user.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
