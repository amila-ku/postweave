"""SQLAlchemy repository adapters for the workspaces module — Layer 3.

Implements the abstract ports defined in ``use_cases/ports.py`` against the
ORM models in ``frameworks/orm_models.py``. ORM rows never leave this layer;
domain entities are constructed and returned instead.
"""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..entities.workspace import Workspace
from ..entities.workspace_member import WorkspaceMember, WorkspaceRole
from ..frameworks.orm_models import WorkspaceMemberORM, WorkspaceORM
from ..use_cases.ports import WorkspaceMemberRepository, WorkspaceRepository


class SQLAlchemyWorkspaceRepository(WorkspaceRepository):
    """Persistence adapter for :class:`Workspace` aggregates."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    # ---- Read paths ---------------------------------------------------------

    async def get_by_id(self, workspace_id: UUID) -> Workspace | None:
        """Return the active workspace by id, filtering ``deleted_at IS NULL``."""
        stmt = select(WorkspaceORM).where(
            WorkspaceORM.id == workspace_id,
            WorkspaceORM.deleted_at.is_(None),
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def get_by_slug(self, slug: str) -> Workspace | None:
        """Return the active workspace by slug, filtering soft-deleted rows."""
        stmt = select(WorkspaceORM).where(
            WorkspaceORM.slug == slug,
            WorkspaceORM.deleted_at.is_(None),
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def list_for_user(self, user_id: UUID) -> list[Workspace]:
        """Return active workspaces the user is a member of."""
        stmt = (
            select(WorkspaceORM)
            .join(WorkspaceMemberORM, WorkspaceMemberORM.workspace_id == WorkspaceORM.id)
            .where(
                WorkspaceMemberORM.user_id == user_id,
                WorkspaceORM.deleted_at.is_(None),
            )
            .order_by(WorkspaceORM.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def list_due_for_hard_delete(self, *, now: datetime) -> list[Workspace]:
        """Return workspaces whose ``deletion_scheduled_at`` is at/below ``now``.

        Includes soft-deleted rows on purpose — this is the admin/worker path.
        """
        stmt = select(WorkspaceORM).where(
            WorkspaceORM.deletion_scheduled_at.is_not(None),
            WorkspaceORM.deletion_scheduled_at <= now,
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    # ---- Write paths --------------------------------------------------------

    async def save(self, workspace: Workspace) -> None:
        """Insert or update a workspace via SQLAlchemy ``merge``."""
        orm = self._to_orm(workspace)
        await self._session.merge(orm)
        await self._session.flush()

    async def update_settings(
        self,
        workspace_id: UUID,
        *,
        name: str | None = None,
        default_timezone: str | None = None,
    ) -> None:
        """Update only the supplied settings columns in a single statement."""
        values: dict[str, str] = {}
        if name is not None:
            values["name"] = name
        if default_timezone is not None:
            values["default_timezone"] = default_timezone
        if not values:
            return
        stmt = (
            update(WorkspaceORM)
            .where(WorkspaceORM.id == workspace_id, WorkspaceORM.deleted_at.is_(None))
            .values(**values)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def hard_delete(self, workspace_id: UUID) -> None:
        """Physically remove the workspace row.

        Bypasses the soft-delete filter — called only by the GDPR purge worker.
        Foreign-key cascades on ``workspace_members`` handle child rows.
        """
        orm = await self._session.get(WorkspaceORM, workspace_id)
        if orm is not None:
            await self._session.delete(orm)
            await self._session.flush()

    # ---- Mapping ------------------------------------------------------------

    @staticmethod
    def _to_entity(orm: WorkspaceORM) -> Workspace:
        """Map an ORM row to the domain entity."""
        return Workspace(
            id=orm.id,
            name=orm.name,
            slug=orm.slug,
            owner_id=orm.owner_id,
            default_timezone=orm.default_timezone,
            created_at=orm.created_at,
            deleted_at=orm.deleted_at,
            deletion_scheduled_at=orm.deletion_scheduled_at,
        )

    @staticmethod
    def _to_orm(entity: Workspace) -> WorkspaceORM:
        """Map a domain entity to an ORM row suitable for ``merge``."""
        return WorkspaceORM(
            id=entity.id,
            name=entity.name,
            slug=entity.slug,
            owner_id=entity.owner_id,
            default_timezone=entity.default_timezone,
            deleted_at=entity.deleted_at,
            deletion_scheduled_at=entity.deletion_scheduled_at,
        )


class SQLAlchemyWorkspaceMemberRepository(WorkspaceMemberRepository):
    """Persistence adapter for :class:`WorkspaceMember` rows."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def save(self, member: WorkspaceMember) -> None:
        """Insert or update a membership row via ``merge``."""
        orm = WorkspaceMemberORM(
            id=member.id,
            workspace_id=member.workspace_id,
            user_id=member.user_id,
            role=member.role,
        )
        await self._session.merge(orm)
        await self._session.flush()

    async def list_by_workspace(self, workspace_id: UUID) -> list[WorkspaceMember]:
        """Return all memberships for the workspace ordered by creation."""
        stmt = (
            select(WorkspaceMemberORM)
            .where(WorkspaceMemberORM.workspace_id == workspace_id)
            .order_by(WorkspaceMemberORM.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def get(self, workspace_id: UUID, user_id: UUID) -> WorkspaceMember | None:
        """Return the (workspace, user) membership or ``None`` if not present."""
        stmt = select(WorkspaceMemberORM).where(
            WorkspaceMemberORM.workspace_id == workspace_id,
            WorkspaceMemberORM.user_id == user_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def list_active_by_user(self, user_id: UUID) -> list[WorkspaceMember]:
        """Return the user's memberships in non-deleted workspaces, oldest first."""
        stmt = (
            select(WorkspaceMemberORM)
            .join(WorkspaceORM, WorkspaceORM.id == WorkspaceMemberORM.workspace_id)
            .where(
                WorkspaceMemberORM.user_id == user_id,
                WorkspaceORM.deleted_at.is_(None),
            )
            .order_by(WorkspaceMemberORM.created_at.asc(), WorkspaceMemberORM.id.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def delete_for_workspace(self, workspace_id: UUID) -> None:
        """Remove every membership for the workspace."""
        stmt = select(WorkspaceMemberORM).where(WorkspaceMemberORM.workspace_id == workspace_id)
        rows = (await self._session.execute(stmt)).scalars().all()
        for row in rows:
            await self._session.delete(row)
        await self._session.flush()

    @staticmethod
    def _to_entity(orm: WorkspaceMemberORM) -> WorkspaceMember:
        """Map a membership ORM row to the domain entity."""
        return WorkspaceMember(
            id=orm.id,
            workspace_id=orm.workspace_id,
            user_id=orm.user_id,
            role=cast(WorkspaceRole, orm.role),
            created_at=orm.created_at,
        )
