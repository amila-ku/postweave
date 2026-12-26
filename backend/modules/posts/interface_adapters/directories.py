"""Read adapters for channels, workspaces and media — Layer 3.

Implement the posts module's read ports with narrow, read-only queries.
They select only the columns scheduling needs: the channel query in
particular never loads or decrypts OAuth tokens, so one undecryptable
token can't block scheduling, and no secrets are held in memory for it.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modules.channels.shared.frameworks.orm_models import ChannelORM
from modules.media.frameworks.orm_models import MediaAssetORM
from modules.workspaces.frameworks.orm_models import WorkspaceORM

from ..entities.channel_targeting import TargetChannel
from ..entities.publish_rules import PostableMedia
from ..use_cases.ports import ChannelDirectory, WorkspaceDirectory

_ACTIVE_CHANNEL_STATUS = "ACTIVE"
_READY_MEDIA_STATUS = "READY"


class SQLAlchemyChannelDirectory(ChannelDirectory):
    """Lists a workspace's channels without touching their tokens."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def list_for_workspace(self, workspace_id: UUID) -> list[TargetChannel]:
        """Return non-deleted channels of the workspace, oldest first."""
        stmt = (
            select(
                ChannelORM.id,
                ChannelORM.platform,
                ChannelORM.display_name,
                ChannelORM.external_account_id,
                ChannelORM.status,
            )
            .where(ChannelORM.workspace_id == workspace_id, ChannelORM.deleted_at.is_(None))
            .order_by(ChannelORM.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            TargetChannel(
                id=row.id,
                platform=row.platform,
                name=row.display_name or row.external_account_id,
                is_active=row.status == _ACTIVE_CHANNEL_STATUS,
            )
            for row in rows
        ]


class SQLAlchemyWorkspaceDirectory(WorkspaceDirectory):
    """Reads a workspace's timezone and its media assets."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def get_timezone(self, workspace_id: UUID) -> str:
        """Return the workspace's default timezone, or ``"UTC"`` if not found."""
        stmt = select(WorkspaceORM.default_timezone).where(
            WorkspaceORM.id == workspace_id, WorkspaceORM.deleted_at.is_(None)
        )
        value = (await self._session.execute(stmt)).scalar_one_or_none()
        return value or "UTC"

    async def get_media(self, workspace_id: UUID, media_ids: list[UUID]) -> list[PostableMedia]:
        """Return the workspace's non-deleted assets among ``media_ids``."""
        if not media_ids:
            return []
        stmt = select(MediaAssetORM.id, MediaAssetORM.workspace_id, MediaAssetORM.status).where(
            MediaAssetORM.id.in_(media_ids),
            MediaAssetORM.workspace_id == workspace_id,
            MediaAssetORM.deleted_at.is_(None),
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            PostableMedia(
                id=row.id,
                workspace_id=row.workspace_id,
                is_ready=row.status == _READY_MEDIA_STATUS,
            )
            for row in rows
        ]
