"""SQLAlchemy repository adapters for the posts module — Layer 3.

Implements the abstract ports from ``use_cases/ports.py`` against the ORM
models in ``frameworks/orm_models.py``. ORM rows never leave this layer —
domain entities are reconstructed on read, and ``merge``-d on write.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..entities.post import Post, PostStatus
from ..entities.post_channel import PostChannel, PostChannelStatus
from ..frameworks.orm_models import PostChannelORM, PostMediaORM, PostORM
from ..use_cases.ports import PostChannelRepository, PostMediaRepository, PostRepository


class SQLAlchemyPostRepository(PostRepository):
    """Persistence adapter for :class:`Post` aggregates."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    # ---- Read paths ---------------------------------------------------------

    async def get_by_id(self, post_id: UUID) -> Post | None:
        """Return the active post by id (filters ``deleted_at IS NULL``)."""
        stmt = select(PostORM).where(
            PostORM.id == post_id,
            PostORM.deleted_at.is_(None),
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def list_by_workspace(
        self,
        workspace_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Post]:
        """Return active posts for the workspace, newest first."""
        stmt = (
            select(PostORM)
            .where(
                PostORM.workspace_id == workspace_id,
                PostORM.deleted_at.is_(None),
            )
            .order_by(PostORM.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def list_calendar(
        self,
        workspace_id: UUID,
        *,
        start: datetime,
        end: datetime,
    ) -> list[Post]:
        """Return scheduled/published posts inside the half-open ``[start, end)`` UTC window."""
        stmt = (
            select(PostORM)
            .where(
                PostORM.workspace_id == workspace_id,
                PostORM.deleted_at.is_(None),
                PostORM.scheduled_at_utc.is_not(None),
                PostORM.scheduled_at_utc >= start,
                PostORM.scheduled_at_utc < end,
            )
            .order_by(PostORM.scheduled_at_utc.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def list_queue(
        self,
        workspace_id: UUID,
        *,
        after: datetime,
        limit: int = 20,
    ) -> list[Post]:
        """Return the next ``limit`` SCHEDULED posts strictly after ``after``."""
        stmt = (
            select(PostORM)
            .where(
                PostORM.workspace_id == workspace_id,
                PostORM.deleted_at.is_(None),
                PostORM.status == PostStatus.SCHEDULED.value,
                PostORM.scheduled_at_utc.is_not(None),
                PostORM.scheduled_at_utc > after,
            )
            .order_by(PostORM.scheduled_at_utc.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def list_due(self, *, now: datetime, limit: int = 100) -> list[Post]:
        """Return SCHEDULED posts where ``scheduled_at_utc <= now``."""
        stmt = (
            select(PostORM)
            .where(
                PostORM.deleted_at.is_(None),
                PostORM.status == PostStatus.SCHEDULED.value,
                PostORM.scheduled_at_utc.is_not(None),
                PostORM.scheduled_at_utc <= now,
            )
            .order_by(PostORM.scheduled_at_utc.asc())
            .limit(limit)
            # Rows another poller has locked are skipped, not read twice: with
            # the leader lock, this is the second guard against double enqueue.
            .with_for_update(skip_locked=True)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    # ---- Write paths --------------------------------------------------------

    async def save(self, post: Post) -> None:
        """Insert or update a post via ``merge``."""
        orm = self._to_orm(post)
        await self._session.merge(orm)
        await self._session.flush()

    # ---- Mapping ------------------------------------------------------------

    @staticmethod
    def _to_entity(orm: PostORM) -> Post:
        """Map an ORM row to the domain :class:`Post` entity."""
        return Post(
            id=orm.id,
            workspace_id=orm.workspace_id,
            created_by=orm.created_by,
            content=dict(orm.content) if orm.content else {},
            status=PostStatus(orm.status),
            scheduled_at_utc=orm.scheduled_at_utc,
            user_timezone=orm.user_timezone,
            created_at=orm.created_at,
            updated_at=orm.updated_at,
            deleted_at=orm.deleted_at,
        )

    @staticmethod
    def _to_orm(entity: Post) -> PostORM:
        """Map a domain :class:`Post` to an ORM row suitable for ``merge``."""
        return PostORM(
            id=entity.id,
            workspace_id=entity.workspace_id,
            created_by=entity.created_by,
            content=entity.content or {},
            status=entity.status.value,
            scheduled_at_utc=entity.scheduled_at_utc,
            user_timezone=entity.user_timezone,
            deleted_at=entity.deleted_at,
        )


class SQLAlchemyPostChannelRepository(PostChannelRepository):
    """Persistence adapter for :class:`PostChannel` fan-out rows."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def get_by_id(self, post_channel_id: UUID) -> PostChannel | None:
        """Return the post-channel row, or ``None``."""
        row = await self._session.get(PostChannelORM, post_channel_id)
        return self._to_entity(row) if row else None

    async def get_by_provider_post_id(self, provider_post_id: str) -> PostChannel | None:
        """Return the fan-out row for a provider post id (ADR-016 webhook/poll reconcile)."""
        stmt = select(PostChannelORM).where(PostChannelORM.provider_post_id == provider_post_id)
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def list_by_post(self, post_id: UUID) -> list[PostChannel]:
        """Return all fan-out rows for a post (ordered by ``created_at``)."""
        stmt = (
            select(PostChannelORM)
            .where(PostChannelORM.post_id == post_id)
            .order_by(PostChannelORM.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def save(self, post_channel: PostChannel) -> None:
        """Insert or update a fan-out row via ``merge``."""
        orm = self._to_orm(post_channel)
        await self._session.merge(orm)
        await self._session.flush()

    async def list_stranded(self, *, stale_before: datetime, limit: int = 100) -> list[PostChannel]:
        """Return PENDING rows of posts stuck in PUBLISHING since before ``stale_before``."""
        stmt = (
            select(PostChannelORM)
            .join(PostORM, PostORM.id == PostChannelORM.post_id)
            .where(
                PostORM.deleted_at.is_(None),
                PostORM.status == PostStatus.PUBLISHING.value,
                PostORM.updated_at < stale_before,
                PostChannelORM.status == PostChannelStatus.PENDING.value,
                or_(
                    PostChannelORM.next_retry_at.is_(None),
                    PostChannelORM.next_retry_at < stale_before,
                ),
            )
            .order_by(PostORM.updated_at.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_entity(r) for r in rows]

    async def save_many(self, post_channels: list[PostChannel]) -> None:
        """Insert/update many fan-out rows in the active session."""
        for pc in post_channels:
            await self._session.merge(self._to_orm(pc))
        await self._session.flush()

    async def delete_for_post(self, post_id: UUID) -> None:
        """Remove all fan-out rows for the post."""
        stmt = select(PostChannelORM).where(PostChannelORM.post_id == post_id)
        rows = (await self._session.execute(stmt)).scalars().all()
        for row in rows:
            await self._session.delete(row)
        await self._session.flush()

    @staticmethod
    def _to_entity(orm: PostChannelORM) -> PostChannel:
        """Map an ORM row to the domain :class:`PostChannel` entity."""
        return PostChannel(
            id=orm.id,
            post_id=orm.post_id,
            channel_id=orm.channel_id,
            status=PostChannelStatus(orm.status),
            platform_post_id=orm.platform_post_id,
            platform_url=orm.platform_url,
            provider_post_id=orm.provider_post_id,
            attempt_count=orm.attempt_count,
            last_error=orm.last_error,
            next_retry_at=orm.next_retry_at,
            scheduled_at_utc=orm.scheduled_at_utc,
            published_at=orm.published_at,
            tiktok_disclosure_type=orm.tiktok_disclosure_type,
            tiktok_allow_comment=orm.tiktok_allow_comment,
            tiktok_allow_duet=orm.tiktok_allow_duet,
            tiktok_allow_stitch=orm.tiktok_allow_stitch,
            created_at=orm.created_at,
            updated_at=orm.updated_at,
        )

    @staticmethod
    def _to_orm(entity: PostChannel) -> PostChannelORM:
        """Map a domain :class:`PostChannel` to an ORM row suitable for ``merge``."""
        return PostChannelORM(
            id=entity.id,
            post_id=entity.post_id,
            channel_id=entity.channel_id,
            status=entity.status.value,
            platform_post_id=entity.platform_post_id,
            platform_url=entity.platform_url,
            provider_post_id=entity.provider_post_id,
            attempt_count=entity.attempt_count,
            last_error=entity.last_error,
            next_retry_at=entity.next_retry_at,
            scheduled_at_utc=entity.scheduled_at_utc,
            published_at=entity.published_at,
            tiktok_disclosure_type=entity.tiktok_disclosure_type,
            tiktok_allow_comment=entity.tiktok_allow_comment,
            tiktok_allow_duet=entity.tiktok_allow_duet,
            tiktok_allow_stitch=entity.tiktok_allow_stitch,
        )


class SQLAlchemyPostMediaRepository(PostMediaRepository):
    """Persistence adapter for the ``post_media`` join table."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def link(self, post_id: UUID, media_ids: list[UUID]) -> None:
        """Insert one row per media id, positioned by list order."""
        for position, media_id in enumerate(media_ids):
            self._session.add(PostMediaORM(post_id=post_id, media_id=media_id, position=position))
        await self._session.flush()
