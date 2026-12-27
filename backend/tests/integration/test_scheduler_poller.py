"""Integration tests for the scheduler poller and leader lock (#54, ADR-005).

Need a migrated Postgres (``DATABASE_URL``) and Redis (``REDIS_URL``), as in
CI's ``backend-integration`` job. Rows are committed (the poller uses its own
transaction) and deleted again afterwards.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from arq.connections import ArqRedis, RedisSettings, create_pool
from sqlalchemy import delete, select

from core.config import settings
from core.db import session_scope
from core.scheduler_lock import LEADER_LOCK_KEY, SchedulerLeaderLock
from core.worker import WorkerSettings
from modules.auth.frameworks.orm_models import UserORM
from modules.channels.shared.frameworks.orm_models import ChannelORM
from modules.posts.frameworks.orm_models import PostChannelORM, PostORM
from modules.scheduler.frameworks.scheduler import poll_and_enqueue
from modules.workspaces.frameworks.orm_models import WorkspaceORM

pytestmark = pytest.mark.integration


@dataclass
class _Rows:
    user_id: UUID
    workspace_id: UUID
    channel_id: UUID


@pytest_asyncio.fixture
async def rows() -> AsyncIterator[_Rows]:
    """A user, workspace and channel to hang posts on; removed after the test."""
    ids = _Rows(user_id=uuid4(), workspace_id=uuid4(), channel_id=uuid4())
    async with session_scope() as session:
        session.add(
            UserORM(id=ids.user_id, email=f"{ids.user_id}@example.invalid", password_hash="x")
        )
        await session.flush()
        session.add(
            WorkspaceORM(
                id=ids.workspace_id,
                name="Poller test",
                slug=f"poller-{ids.workspace_id.hex[:12]}",
                owner_id=ids.user_id,
            )
        )
        await session.flush()
        session.add(
            ChannelORM(
                id=ids.channel_id,
                workspace_id=ids.workspace_id,
                platform="twitter",
                external_account_id="ext-1",
                encrypted_access_token="not-a-real-token",
            )
        )
    try:
        yield ids
    finally:
        async with session_scope() as session:
            post_ids = select(PostORM.id).where(PostORM.workspace_id == ids.workspace_id)
            await session.execute(
                delete(PostChannelORM).where(PostChannelORM.post_id.in_(post_ids))
            )
            await session.execute(delete(PostORM).where(PostORM.workspace_id == ids.workspace_id))
            await session.execute(delete(ChannelORM).where(ChannelORM.id == ids.channel_id))
            await session.execute(delete(WorkspaceORM).where(WorkspaceORM.id == ids.workspace_id))
            await session.execute(delete(UserORM).where(UserORM.id == ids.user_id))


@pytest_asyncio.fixture
async def arq(redis_client: Any) -> AsyncIterator[ArqRedis]:
    """An ARQ client on the worker's queue, over a flushed Redis DB."""
    del redis_client  # requested for its flush before and after
    pool = await create_pool(
        RedisSettings.from_dsn(settings.redis_url),
        default_queue_name=WorkerSettings.queue_name,
    )
    try:
        yield pool
    finally:
        await pool.aclose()


async def _add_post(rows: _Rows, *, status: str, scheduled_at: datetime) -> tuple[UUID, UUID]:
    """Insert a post with one PENDING fan-out row; return ``(post_id, post_channel_id)``."""
    post_id, pc_id = uuid4(), uuid4()
    async with session_scope() as session:
        session.add(
            PostORM(
                id=post_id,
                workspace_id=rows.workspace_id,
                created_by=rows.user_id,
                content={"twitter": {"text": "hello"}},
                status=status,
                scheduled_at_utc=scheduled_at,
                user_timezone="UTC",
            )
        )
        await session.flush()
        session.add(
            PostChannelORM(
                id=pc_id,
                post_id=post_id,
                channel_id=rows.channel_id,
                status="PENDING",
                scheduled_at_utc=scheduled_at,
            )
        )
    return post_id, pc_id


async def _status(post_id: UUID) -> str:
    async with session_scope() as session:
        post = await session.get(PostORM, post_id)
        assert post is not None
        return post.status


async def _queued_publish_ids(arq: ArqRedis) -> list[str]:
    jobs = await arq.queued_jobs(queue_name=WorkerSettings.queue_name)
    return [job.args[0] for job in jobs if job.function == "publish_post_job"]


@pytest.mark.asyncio
async def test_due_post_moves_to_publishing_and_gets_a_publish_job(
    rows: _Rows, arq: ArqRedis
) -> None:
    now = datetime.now(UTC)
    due_post, due_pc = await _add_post(
        rows, status="SCHEDULED", scheduled_at=now - timedelta(minutes=1)
    )
    later_post, later_pc = await _add_post(
        rows, status="SCHEDULED", scheduled_at=now + timedelta(hours=1)
    )
    draft_post, draft_pc = await _add_post(
        rows, status="DRAFT", scheduled_at=now - timedelta(minutes=1)
    )

    await poll_and_enqueue(arq)

    assert await _status(due_post) == "PUBLISHING"
    assert await _status(later_post) == "SCHEDULED"
    assert await _status(draft_post) == "DRAFT"
    queued = await _queued_publish_ids(arq)
    assert str(due_pc) in queued
    assert str(later_pc) not in queued
    assert str(draft_pc) not in queued


@pytest.mark.asyncio
async def test_a_second_poll_does_not_enqueue_the_same_post_again(
    rows: _Rows, arq: ArqRedis
) -> None:
    _, pc_id = await _add_post(
        rows, status="SCHEDULED", scheduled_at=datetime.now(UTC) - timedelta(minutes=1)
    )

    await poll_and_enqueue(arq)
    await poll_and_enqueue(arq)

    assert (await _queued_publish_ids(arq)).count(str(pc_id)) == 1


@pytest.mark.asyncio
async def test_leadership_is_sticky_until_released(redis_client: Any) -> None:
    """The leader keeps the key alive (the ADR-005 health signal); others wait."""
    leader = SchedulerLeaderLock(redis_client, ttl_seconds=45)
    other = SchedulerLeaderLock(redis_client, ttl_seconds=45)

    assert await leader.acquire_or_extend() is True
    assert await other.acquire_or_extend() is False
    assert await leader.acquire_or_extend() is True  # extends its own key
    assert await redis_client.get(LEADER_LOCK_KEY) == leader.token
    assert 0 < await redis_client.ttl(LEADER_LOCK_KEY) <= 45

    assert await leader.release() is True
    assert await other.acquire_or_extend() is True
    assert await leader.acquire_or_extend() is False


@pytest.mark.asyncio
async def test_a_dead_leaders_key_expires_and_another_takes_over(redis_client: Any) -> None:
    leader = SchedulerLeaderLock(redis_client, ttl_seconds=45)
    other = SchedulerLeaderLock(redis_client, ttl_seconds=45)
    assert await leader.acquire_or_extend() is True

    await redis_client.delete(LEADER_LOCK_KEY)  # stand-in for the TTL running out

    assert await other.acquire_or_extend() is True
    assert await leader.acquire_or_extend() is False
