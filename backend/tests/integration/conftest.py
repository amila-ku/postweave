"""Fixtures for integration tests (real Postgres and Redis).

Two safety rules apply to every test here:

* They only run against a dedicated test database and Redis DB
  (CLAUDE.md §10.2: "Never use production DB — always isolated test DB").
  The tests commit rows, flush Redis and run the scheduler, which acts on
  *every* due post in the database, so pointed at a dev database they would
  publish or strand real posts. Anything else is skipped, not run.
* pytest-asyncio gives each test its own event loop, but ``core.db`` and
  ``core.redis_client`` keep module-level clients bound to the loop that first
  used them. Both are closed after every test so the next test creates fresh
  ones on its own loop. As an autouse fixture this is set up first, so it is
  torn down last, after the test's own fixtures have cleaned up.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url

from core.config import settings
from core.db import dispose_engine
from core.redis_client import close_redis


def _unsafe_target() -> str | None:
    """Return why the configured DB/Redis aren't test instances, or ``None``."""
    db = make_url(settings.database_url)
    if not db.drivername.startswith("postgresql") or not (db.database or "").endswith("_test"):
        return f"DATABASE_URL must name a Postgres database ending in _test (got {db.database!r})"
    redis_db = settings.redis_url.rsplit("/", 1)[-1]
    if not redis_db.isdigit() or int(redis_db) == 0:
        return "REDIS_URL must select a non-zero Redis DB (e.g. /15); tests flush it"
    return None


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip every integration test unless DB and Redis are dedicated test instances."""
    reason = _unsafe_target()
    if reason is None:
        return
    skip = pytest.mark.skip(reason=f"integration tests need test instances: {reason}")
    for item in items:
        if "tests/integration/" in item.nodeid.replace("\\", "/"):
            item.add_marker(skip)


@pytest_asyncio.fixture(autouse=True)
async def _fresh_clients_per_test() -> AsyncIterator[None]:
    """Dispose the shared DB engine and Redis client after each test."""
    yield
    await dispose_engine()
    await close_redis()
