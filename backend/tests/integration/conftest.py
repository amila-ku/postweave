"""Fixtures for integration tests (real Postgres and Redis).

pytest-asyncio gives each test its own event loop, but ``core.db`` and
``core.redis_client`` keep module-level clients bound to the loop that first
used them. Close both after every test so the next test creates fresh ones on
its own loop. As an autouse fixture this is set up first, so it is torn down
last, after the test's own fixtures have cleaned up.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest_asyncio

from core.db import dispose_engine
from core.redis_client import close_redis


@pytest_asyncio.fixture(autouse=True)
async def _fresh_clients_per_test() -> AsyncIterator[None]:
    """Dispose the shared DB engine and Redis client after each test."""
    yield
    await dispose_engine()
    await close_redis()
