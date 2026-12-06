"""Optional FastAPI router for the scheduler module — Layer 4.

Exposes a single ``GET /scheduler/health`` endpoint reporting the current
state of the Redis leader lock (ADR-005). Not registered in ``main.py`` by
default — import and include explicitly when needed.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from core.redis_client import get_redis
from core.scheduler_lock import LEADER_LOCK_KEY
from shared.schemas import envelope

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/health", status_code=status.HTTP_200_OK)
async def scheduler_health() -> dict:
    """Return the state of the Redis scheduler leader lock.

    ``leader_lock_held`` is ``True`` whenever any instance currently holds
    the lock — this is the cheap liveness signal for ADR-005's "alert if no
    leader for > 90s" rule.
    """
    redis = get_redis()
    value = await redis.get(LEADER_LOCK_KEY)
    ttl = await redis.ttl(LEADER_LOCK_KEY)
    return envelope(
        {
            "leader_lock_key": LEADER_LOCK_KEY,
            "leader_lock_held": value is not None,
            "leader_lock_ttl_seconds": int(ttl) if isinstance(ttl, int) and ttl > 0 else None,
        }
    )
