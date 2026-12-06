"""SQLAlchemy repository adapter for the media module — Layer 3."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..entities.media_asset import MediaAsset, MediaStatus
from ..frameworks.orm_models import MediaAssetORM
from ..use_cases.ports import MediaRepository


class SQLAlchemyMediaRepository(MediaRepository):
    """Persistence adapter for :class:`MediaAsset` aggregates."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def get_by_id(self, media_id: UUID) -> MediaAsset | None:
        """Return the active asset (filters ``deleted_at IS NULL``)."""
        stmt = select(MediaAssetORM).where(
            MediaAssetORM.id == media_id,
            MediaAssetORM.deleted_at.is_(None),
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def save(self, asset: MediaAsset) -> None:
        """Insert or update an asset via ``merge``."""
        orm = self._to_orm(asset)
        await self._session.merge(orm)
        await self._session.flush()

    async def list_for_workspace(
        self,
        workspace_id: UUID,
        *,
        limit: int = 50,
        cursor: UUID | None = None,
    ) -> list[MediaAsset]:
        """Return the next page of non-deleted assets, ordered by id DESC.

        Assets are time-ordered (ULID-derived UUIDs), so id-cursor pagination
        gives a stable newest-first feed without a separate ``created_at``
        comparison.
        """
        stmt = select(MediaAssetORM).where(MediaAssetORM.deleted_at.is_(None))
        stmt = stmt.where(MediaAssetORM.workspace_id == workspace_id)
        if cursor is not None:
            stmt = stmt.where(MediaAssetORM.id < cursor)
        stmt = stmt.order_by(MediaAssetORM.id.desc()).limit(limit)
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    @staticmethod
    def _to_entity(orm: MediaAssetORM) -> MediaAsset:
        """Map an ORM row to the domain entity."""
        return MediaAsset(
            id=orm.id,
            workspace_id=orm.workspace_id,
            uploaded_by=orm.uploaded_by,
            r2_key=orm.r2_key,
            cdn_url=orm.cdn_url,
            mime_type=orm.mime_type,
            file_size_bytes=orm.file_size_bytes,
            width_px=orm.width_px,
            height_px=orm.height_px,
            duration_seconds=orm.duration_seconds,
            status=MediaStatus(orm.status),
            created_at=orm.created_at,
            updated_at=orm.updated_at,
            deleted_at=orm.deleted_at,
        )

    @staticmethod
    def _to_orm(entity: MediaAsset) -> MediaAssetORM:
        """Map a domain entity to an ORM row suitable for ``merge``."""
        return MediaAssetORM(
            id=entity.id,
            workspace_id=entity.workspace_id,
            uploaded_by=entity.uploaded_by,
            r2_key=entity.r2_key,
            cdn_url=entity.cdn_url,
            mime_type=entity.mime_type,
            file_size_bytes=entity.file_size_bytes,
            width_px=entity.width_px,
            height_px=entity.height_px,
            duration_seconds=entity.duration_seconds,
            status=entity.status.value,
            deleted_at=entity.deleted_at,
        )
