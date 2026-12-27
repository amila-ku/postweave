"""The GDPR purge hard-deletes workspaces that have posts (#55, ADR-009).

``post_channels.channel_id`` and ``post_media.media_id`` were ``ON DELETE
RESTRICT``, so deleting a workspace with a scheduled post failed as soon as
the cascade reached its channels or media. Needs a migrated Postgres.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from core.db import session_scope
from modules.auth.frameworks.orm_models import UserORM
from modules.channels.shared.frameworks.orm_models import ChannelORM
from modules.media.frameworks.orm_models import MediaAssetORM
from modules.posts.frameworks.orm_models import PostChannelORM, PostMediaORM, PostORM
from modules.workspaces.frameworks.orm_models import WorkspaceORM
from modules.workspaces.frameworks.worker import handle_gdpr_purge

from .factories import (
    MediaAssetFactory,
    PostChannelFactory,
    PostFactory,
    PostMediaFactory,
    add_workspace_graph,
)

pytestmark = pytest.mark.integration


async def _workspace_with_a_scheduled_post(
    *, deletion_due: bool
) -> tuple[WorkspaceORM, UserORM, ChannelORM, MediaAssetORM]:
    """Commit a workspace with a channel, media and a post that uses both."""
    async with session_scope() as session:
        user, workspace, channel = await add_workspace_graph(session)
        media = MediaAssetFactory.build(workspace_id=workspace.id, uploaded_by=user.id)
        post = PostFactory.build(workspace_id=workspace.id, created_by=user.id)
        session.add_all([media, post])
        await session.flush()
        session.add_all(
            [
                PostChannelFactory.build(
                    post_id=post.id, channel_id=channel.id, scheduled_at_utc=post.scheduled_at_utc
                ),
                PostMediaFactory.build(post_id=post.id, media_id=media.id),
            ]
        )
        if deletion_due:
            now = datetime.now(UTC)
            workspace.deleted_at = now - timedelta(days=31)
            workspace.deletion_scheduled_at = now - timedelta(days=1)
    return workspace, user, channel, media


async def _count(model: type, **where: object) -> int:
    async with session_scope() as session:
        stmt = select(func.count()).select_from(model)
        for column, value in where.items():
            stmt = stmt.where(getattr(model, column) == value)
        return int((await session.execute(stmt)).scalar_one())


@pytest.mark.asyncio
async def test_purge_hard_deletes_a_workspace_with_posts_channels_and_media() -> None:
    workspace, user, _, _ = await _workspace_with_a_scheduled_post(deletion_due=True)
    try:
        result = await handle_gdpr_purge({})

        assert str(workspace.id) in result["purged_workspace_ids"]
        assert await _count(WorkspaceORM, id=workspace.id) == 0
        assert await _count(PostORM, workspace_id=workspace.id) == 0
        assert await _count(ChannelORM, workspace_id=workspace.id) == 0
        assert await _count(MediaAssetORM, workspace_id=workspace.id) == 0
    finally:
        async with session_scope() as session:
            await session.execute(delete(WorkspaceORM).where(WorkspaceORM.id == workspace.id))
            await session.execute(delete(UserORM).where(UserORM.id == user.id))


@pytest.mark.asyncio
async def test_a_channel_or_media_a_post_uses_still_cannot_be_deleted_on_its_own() -> None:
    """NO ACTION keeps the RESTRICT guarantee for direct deletes."""
    workspace, user, channel, media = await _workspace_with_a_scheduled_post(deletion_due=False)
    try:
        with pytest.raises(IntegrityError):
            async with session_scope() as session:
                await session.execute(delete(ChannelORM).where(ChannelORM.id == channel.id))
        with pytest.raises(IntegrityError):
            async with session_scope() as session:
                await session.execute(delete(MediaAssetORM).where(MediaAssetORM.id == media.id))
        assert await _count(PostChannelORM, channel_id=channel.id) == 1
        assert await _count(PostMediaORM, media_id=media.id) == 1
    finally:
        async with session_scope() as session:
            await session.execute(delete(WorkspaceORM).where(WorkspaceORM.id == workspace.id))
            await session.execute(delete(UserORM).where(UserORM.id == user.id))
