"""Presenters — Layer 3.

Translate use-case output DTOs into HTTP response schemas (Pydantic models).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ..use_cases.create_workspace import CreateWorkspaceOutput
from ..use_cases.delete_workspace import DeleteWorkspaceOutput
from ..use_cases.get_current_workspace import CurrentWorkspaceOutput
from ..use_cases.get_my_workspaces import GetMyWorkspacesOutput


class WorkspaceResponse(BaseModel):
    """HTTP response body for a single workspace."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    owner_id: UUID
    default_timezone: str
    created_at: datetime | None = None


class CurrentWorkspaceResponse(WorkspaceResponse):
    """A workspace plus the caller's role (``OWNER``, ``EDITOR`` or ``VIEWER``)."""

    role: str


class WorkspaceListResponse(BaseModel):
    """HTTP response body for ``GET /workspaces/me``."""

    items: list[WorkspaceResponse]


class WorkspaceDeletionResponse(BaseModel):
    """HTTP response body for ``DELETE /workspaces/{id}``."""

    id: UUID
    deleted_at: datetime
    deletion_scheduled_at: datetime


class WorkspacePresenter:
    """Static helpers mapping output DTOs to response models."""

    @staticmethod
    def current(output: CurrentWorkspaceOutput) -> CurrentWorkspaceResponse:
        """Translate :class:`CurrentWorkspaceOutput` to :class:`CurrentWorkspaceResponse`."""
        ws = output.workspace
        return CurrentWorkspaceResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            owner_id=ws.owner_id,
            default_timezone=ws.default_timezone,
            created_at=ws.created_at,
            role=output.role,
        )

    @staticmethod
    def created(output: CreateWorkspaceOutput) -> WorkspaceResponse:
        """Translate :class:`CreateWorkspaceOutput` to :class:`WorkspaceResponse`."""
        return WorkspaceResponse(
            id=output.workspace_id,
            name=output.name,
            slug=output.slug,
            owner_id=output.owner_id,
            default_timezone=output.default_timezone,
            created_at=output.created_at,
        )

    @staticmethod
    def listing(output: GetMyWorkspacesOutput) -> WorkspaceListResponse:
        """Translate :class:`GetMyWorkspacesOutput` to :class:`WorkspaceListResponse`."""
        return WorkspaceListResponse(
            items=[
                WorkspaceResponse(
                    id=w.workspace_id,
                    name=w.name,
                    slug=w.slug,
                    owner_id=w.owner_id,
                    default_timezone=w.default_timezone,
                    created_at=w.created_at,
                )
                for w in output.workspaces
            ]
        )

    @staticmethod
    def deletion(output: DeleteWorkspaceOutput) -> WorkspaceDeletionResponse:
        """Translate :class:`DeleteWorkspaceOutput` to :class:`WorkspaceDeletionResponse`."""
        return WorkspaceDeletionResponse(
            id=output.workspace_id,
            deleted_at=output.deleted_at,
            deletion_scheduled_at=output.deletion_scheduled_at,
        )
