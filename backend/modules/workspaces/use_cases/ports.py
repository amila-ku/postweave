"""Abstract output ports for the workspaces module — Layer 2.

Use cases depend on these ABCs; concrete SQLAlchemy implementations live in
``interface_adapters/repositories.py``. This is the dependency inversion
boundary that keeps Layer 2 free of SQLAlchemy / FastAPI imports.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from ..entities.workspace import Workspace
from ..entities.workspace_member import WorkspaceMember


class WorkspaceRepository(ABC):
    """Persistence port for :class:`Workspace` aggregates."""

    @abstractmethod
    async def get_by_id(self, workspace_id: UUID) -> Workspace | None:
        """Return the active workspace by id, or ``None`` if missing/deleted."""

    @abstractmethod
    async def get_by_slug(self, slug: str) -> Workspace | None:
        """Return the active workspace by slug, or ``None`` if missing/deleted."""

    @abstractmethod
    async def save(self, workspace: Workspace) -> None:
        """Insert or update the given workspace."""

    @abstractmethod
    async def update_settings(
        self,
        workspace_id: UUID,
        *,
        name: str | None = None,
        default_timezone: str | None = None,
    ) -> None:
        """Write only the given settings columns; ``None`` leaves a column as it is.

        A targeted ``UPDATE`` so concurrent changes to other fields aren't
        overwritten with stale values.
        """

    @abstractmethod
    async def list_for_user(self, user_id: UUID) -> list[Workspace]:
        """Return all active workspaces the user is a member of."""

    @abstractmethod
    async def list_due_for_hard_delete(self, *, now: datetime) -> list[Workspace]:
        """Return workspaces with ``deletion_scheduled_at < now`` (admin scope)."""

    @abstractmethod
    async def hard_delete(self, workspace_id: UUID) -> None:
        """Physically remove the workspace row (and cascade children)."""


class WorkspaceMemberRepository(ABC):
    """Persistence port for :class:`WorkspaceMember` rows."""

    @abstractmethod
    async def save(self, member: WorkspaceMember) -> None:
        """Insert or update the given membership row."""

    @abstractmethod
    async def list_by_workspace(self, workspace_id: UUID) -> list[WorkspaceMember]:
        """Return all memberships for the workspace."""

    @abstractmethod
    async def get(self, workspace_id: UUID, user_id: UUID) -> WorkspaceMember | None:
        """Return the membership row for (workspace, user) or ``None``."""

    @abstractmethod
    async def list_active_by_user(self, user_id: UUID) -> list[WorkspaceMember]:
        """Return the user's memberships in non-deleted workspaces, oldest first."""

    @abstractmethod
    async def delete_for_workspace(self, workspace_id: UUID) -> None:
        """Remove all memberships for the workspace (used by hard purge)."""
