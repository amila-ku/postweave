"""Redis distributed leader lock for the scheduler (ADR-005).

The scheduler polls the DB every 30s for due posts and enqueues ARQ jobs.
Under multi-instance deployment we MUST guarantee only one instance enqueues
to avoid duplicate publishes.

Implementation: SET NX EX with a token naming the holder. Leadership is
sticky: each process keeps one lock and calls :meth:`acquire_or_extend` every
tick, so the leader extends its own key and the others keep failing to take
it. The key therefore exists whenever a live leader exists, which makes it the
ADR-005 health signal. A dead leader's key expires after the TTL and another
instance takes over on its next tick. On shutdown the holder releases via Lua
compare-and-delete.
"""

from __future__ import annotations

import os
import socket
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from secrets import token_urlsafe
from typing import Any, cast

from redis.asyncio import Redis

LEADER_LOCK_KEY = "scheduler:leader_lock"
DEFAULT_TTL_SECONDS = 45

_RELEASE_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""

_EXTEND_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('PEXPIRE', KEYS[1], ARGV[2])
end
return 0
"""


class SchedulerLeaderLock:
    """Acquires and refreshes the scheduler leader lock."""

    def __init__(self, redis: Redis, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        self._redis = redis
        self._ttl = ttl_seconds
        # Holder identity aids debugging (ADR-005); the random part keeps two
        # locks in one process distinct.
        self._token = f"{socket.gethostname()}:{os.getpid()}:{token_urlsafe(8)}"

    @property
    def token(self) -> str:
        """The value this instance stores in the lock key while it leads."""
        return self._token

    async def acquire(self) -> bool:
        """Try to acquire the lock. Returns True if held by this instance."""
        ok = await self._redis.set(LEADER_LOCK_KEY, self._token, ex=self._ttl, nx=True)
        return bool(ok)

    async def extend(self) -> bool:
        """Extend the lock's TTL. Returns True if still held."""
        ttl_ms = self._ttl * 1000
        # redis-py types eval() as sync-or-async; on the asyncio client it is awaitable.
        result = await cast(
            Awaitable[Any],
            self._redis.eval(_EXTEND_LUA, 1, LEADER_LOCK_KEY, self._token, str(ttl_ms)),
        )
        return bool(result)

    async def acquire_or_extend(self) -> bool:
        """Keep or take leadership. Returns True if this instance leads.

        Extends the key if this instance already holds it, otherwise tries to
        acquire it. Call once per tick with the same instance.
        """
        if await self.extend():
            return True
        return await self.acquire()

    async def release(self) -> bool:
        """Release the lock iff we still hold it."""
        result = await cast(
            Awaitable[Any], self._redis.eval(_RELEASE_LUA, 1, LEADER_LOCK_KEY, self._token)
        )
        return bool(result)

    @asynccontextmanager
    async def held(self) -> AsyncIterator[bool]:
        """Context manager — yields True if this instance is the leader."""
        held_ = await self.acquire()
        try:
            yield held_
        finally:
            if held_:
                await self.release()
