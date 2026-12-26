"""Redis implementation of :class:`IdempotencyStore` — Layer 3.

Each key holds JSON: ``{"state": "pending", "token": ...}`` while a request
runs (short TTL, so a crashed request frees it), then
``{"state": "done", "post_id": ...}`` for a day.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable
from typing import Any, cast
from uuid import UUID, uuid4

from redis.asyncio import Redis

from core.telemetry import get_logger

from ..use_cases.ports import IdempotencyStore, Reservation, StoredScheduleResult

logger = get_logger(__name__)

_KEY_PREFIX = "posts:idem:"
PENDING_TTL_SECONDS = 60
DONE_TTL_SECONDS = 24 * 60 * 60  # matches the compose session TTL

# Replace or delete the key only if it is still pending with our token.
_COMPLETE_SCRIPT = """
local raw = redis.call('get', KEYS[1])
if not raw then return 0 end
local ok, data = pcall(cjson.decode, raw)
if ok and data['state'] == 'pending' and data['token'] == ARGV[1] then
  redis.call('set', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[3]))
  return 1
end
return 0
"""
_RELEASE_SCRIPT = """
local raw = redis.call('get', KEYS[1])
if not raw then return 0 end
local ok, data = pcall(cjson.decode, raw)
if ok and data['state'] == 'pending' and data['token'] == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""

# Delete the key only if it still holds the finished result we looked at.
_FORGET_SCRIPT = """
local raw = redis.call('get', KEYS[1])
if not raw then return 0 end
local ok, data = pcall(cjson.decode, raw)
if ok and data['state'] == 'done' and data['post_id'] == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


def _key(key: str) -> str:
    return f"{_KEY_PREFIX}{key}"


class RedisIdempotencyStore(IdempotencyStore):
    """Stores idempotency keys in Redis (``SET NX`` claims, Lua compare-and-set)."""

    def __init__(self, redis: Redis) -> None:
        """Bind the store to an async Redis client."""
        self._redis = redis

    async def reserve(self, key: str) -> Reservation:
        """Claim ``key`` with ``SET NX``; otherwise report what holds it."""
        token = str(uuid4())
        pending = json.dumps({"state": "pending", "token": token})
        claimed = await self._redis.set(_key(key), pending, nx=True, ex=PENDING_TTL_SECONDS)
        if claimed:
            return Reservation(token=token)

        raw = await self._redis.get(_key(key))
        if raw is None:
            # Expired between SET and GET: try once more.
            claimed = await self._redis.set(_key(key), pending, nx=True, ex=PENDING_TTL_SECONDS)
            return Reservation(token=token) if claimed else Reservation(in_progress=True)
        try:
            data = json.loads(raw)
            if data.get("state") == "done":
                return Reservation(existing=StoredScheduleResult(post_id=UUID(data["post_id"])))
        except (ValueError, KeyError, TypeError, AttributeError):
            logger.warning("posts.idempotency.corrupt_value", key=key)
        return Reservation(in_progress=True)

    async def complete(self, key: str, token: str, result: StoredScheduleResult) -> None:
        """Store ``result`` under ``key`` if ``token`` still owns the claim."""
        done = json.dumps({"state": "done", "post_id": str(result.post_id)})
        await self._eval(_COMPLETE_SCRIPT, key, token, done, str(DONE_TTL_SECONDS))

    async def release(self, key: str, token: str) -> None:
        """Delete the claim on ``key`` if ``token`` still owns it."""
        await self._eval(_RELEASE_SCRIPT, key, token)

    async def forget(self, key: str, post_id: UUID) -> None:
        """Delete ``key`` if it still records ``post_id`` as its finished result."""
        await self._eval(_FORGET_SCRIPT, key, str(post_id))

    async def _eval(self, script: str, key: str, *args: str) -> Any:
        """Run one of this module's constant Lua scripts against ``key``."""
        # Redis EVAL (server-side Lua), not Python eval(): ``script`` is always one
        # of the constants above; only the key and string arguments vary.
        # redis-py types eval() as sync-or-async; on the asyncio client it is awaitable.
        return await cast(Awaitable[Any], self._redis.eval(script, 1, _key(key), *args))
