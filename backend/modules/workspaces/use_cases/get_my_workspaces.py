"""GetMyWorkspacesUseCase — Layer 2.

Lists the active workspaces the calling user belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from .ports import WorkspaceRepository


@dataclass
class GetMyWorkspacesInput:
    """Input DTO for :class:`GetMyWorkspacesUseCase`."""

    user_id: UUID


@dataclass
class WorkspaceSummary:
    """Per-workspace projection returned to the caller."""

    workspace_id: UUID
    name: str
    slug: str
    owner_id: UUID
    default_timezone: str
    created_at: datetime | None


@dataclass
class GetMyWorkspacesOutput:
    """Output DTO returned by :class:`GetMyWorkspacesUseCase`."""

    workspaces: list[WorkspaceSummary]


class GetMyWorkspacesUseCase:
    """Return all workspaces where the user is a member."""

    def __init__(self, workspace_repo: WorkspaceRepository) -> None:
        """Wire the use case with its repository port."""
        self._workspace_repo = workspace_repo

    async def execute(self, input_dto: GetMyWorkspacesInput) -> GetMyWorkspacesOutput:
        """Fetch the workspaces and project to :class:`WorkspaceSummary`."""
        workspaces = await self._workspace_repo.list_for_user(input_dto.user_id)
        return GetMyWorkspacesOutput(
            workspaces=[
                WorkspaceSummary(
                    workspace_id=w.id,
                    name=w.name,
                    slug=w.slug,
                    owner_id=w.owner_id,
                    default_timezone=w.default_timezone,
                    created_at=w.created_at,
                )
                for w in workspaces
            ]
        )
