"""Pytest fixtures shared across unit + integration tests.

Unit tests should rely only on `mock_*` fixtures here — no DB, no Redis.
Integration tests can opt into `db_session` / `redis_client` fixtures.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio

# Ensure imports work regardless of where pytest is invoked.
os.environ.setdefault("ENVIRONMENT", "local")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")


# ---- Event loop ------------------------------------------------------------


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    """Session-scoped event loop so async fixtures can persist across tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ---- ID factory ------------------------------------------------------------


@pytest.fixture
def make_uuid() -> Any:
    """Returns a callable that generates fresh UUIDs."""
    return uuid4


# ---- Generic AsyncMock helpers ---------------------------------------------


@pytest.fixture
def async_mock() -> Any:
    """Returns a fresh AsyncMock instance."""
    return AsyncMock()


# ---- Integration-only fixtures (DB / Redis) --------------------------------


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[Any]:
    """Async SQLAlchemy session bound to the test database.

    Only useful for tests marked `@pytest.mark.integration`. Unit tests should
    mock repositories instead.
    """
    from core.db import get_sessionmaker

    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        try:
            yield session
        finally:
            await session.rollback()


@pytest_asyncio.fixture
async def redis_client() -> AsyncIterator[Any]:
    """Async Redis client bound to a test DB (REDIS_URL DB 15)."""
    from core.redis_client import get_redis

    client = get_redis()
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()


# ---- Identity helpers ------------------------------------------------------


@pytest.fixture
def fake_user_id() -> UUID:
    return uuid4()


@pytest.fixture
def fake_workspace_id() -> UUID:
    return uuid4()
