"""Async Redis client singleton.

Used by RateLimitService (ADR-006), distributed scheduler lock (ADR-005),
ARQ queue, and compose session storage.
"""

from __future__ import annotations

from redis.asyncio import Redis, from_url

from core.config import settings

_redis: Redis | None = None


def get_redis() -> Redis:
    """Return a lazily-initialised async Redis client.

    Uses a connection pool internally. Safe to call repeatedly.
    """
    global _redis
    if _redis is None:
        _redis = from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=64,
            socket_keepalive=True,
            health_check_interval=30,
        )
    return _redis


async def close_redis() -> None:
    """Close the Redis connection — call from FastAPI lifespan shutdown."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
