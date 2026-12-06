"""Redis sliding-window rate limit service (ADR-006).

Shared infrastructure used by every channel gateway before making an
upstream API call. Implements `check_and_consume(key, limit, window_seconds)`.

Design: Redis sorted set per key. Each request inserts a unique score
(timestamp_ms). On check, we prune entries older than window and count.
Atomicity via Lua script.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from redis.asyncio import Redis

from core.exceptions import RateLimitError
from core.telemetry import get_meter

_meter = get_meter(__name__)
_low_remaining = _meter.create_counter(
    "platform.rate_limit.low_remaining",
    description="Increments when remaining quota drops below 20%",
)

_LUA_CHECK_AND_CONSUME = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, 0, now_ms - window_ms)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry_after_ms = window_ms - (now_ms - tonumber(oldest[2]))
  return {0, count, retry_after_ms}
end
redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
return {1, count + 1, 0}
"""


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a rate limit check."""

    allowed: bool
    used: int
    limit: int
    retry_after_seconds: int

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)


class RedisRateLimiter:
    """Sliding-window rate limiter backed by Redis.

    `check_and_consume` atomically tests and records a request. On limit
    exceeded, raises RateLimitError with Retry-After hint, and emits
    `platform.rate_limit.low_remaining` metric when remaining drops below 20%.
    """

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._script_sha: str | None = None

    async def _ensure_script(self) -> str:
        if self._script_sha is None:
            self._script_sha = await self._redis.script_load(_LUA_CHECK_AND_CONSUME)
        return self._script_sha

    async def check_and_consume(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        platform: str | None = None,
    ) -> RateLimitDecision:
        """Consume one slot. Raises RateLimitError if exhausted."""
        sha = await self._ensure_script()
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        member = f"{now_ms}-{key}"

        result = await self._redis.evalsha(
            sha, 1, key, str(now_ms), str(window_ms), str(limit), member
        )
        allowed, used, retry_after_ms = int(result[0]), int(result[1]), int(result[2])
        retry_after_s = max((retry_after_ms + 999) // 1000, 0)

        decision = RateLimitDecision(
            allowed=bool(allowed),
            used=used,
            limit=limit,
            retry_after_seconds=retry_after_s,
        )

        if decision.allowed and decision.remaining / max(limit, 1) < 0.2:
            _low_remaining.add(
                1,
                attributes={
                    "platform": platform or "unknown",
                    "key": key,
                },
            )

        if not decision.allowed:
            raise RateLimitError(
                f"Rate limit exceeded for {key}",
                retry_after_seconds=retry_after_s,
            )
        return decision
