"""Redis-backed `ComposeSessionRepositoryPort` implementation.

Sessions serialize as JSON under `compose:session:{id}` with a 24h TTL.
ADR-015 §16.6: session state is duplicated on the client (Zustand) but
the backend is the source of truth for refresh-safe conversation history.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable
from datetime import datetime
from typing import Any, cast
from uuid import UUID, uuid4

from redis.asyncio import Redis

from core.telemetry import get_logger

from ..entities.compose_session import (
    ChatMessage,
    ComposeSession,
    ScheduledPostRecord,
    SessionStatus,
)
from ..use_cases.ports import ComposeSessionRepositoryPort

logger = get_logger(__name__)

_KEY_PREFIX = "compose:session:"
_TURN_KEY_PREFIX = "compose:turn:"
# Delete the claim only if it is still ours (it may have expired and been
# taken by another turn).
_RELEASE_SCRIPT = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"
)
_DEFAULT_TTL_SECONDS = 24 * 60 * 60  # 24h — ADR-015 / CLAUDE.md §16.6.


def _key(session_id: str) -> str:
    return f"{_KEY_PREFIX}{session_id}"


def _serialise(session: ComposeSession) -> str:
    """Render a `ComposeSession` as the JSON shape stored in Redis."""
    return json.dumps(
        {
            "id": session.id,
            "user_id": str(session.user_id),
            "workspace_id": (str(session.workspace_id) if session.workspace_id else None),
            "status": session.status.value,
            "created_at": session.created_at.isoformat(),
            "updated_at": session.updated_at.isoformat(),
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "created_at": m.created_at.isoformat(),
                    "component_ids": list(m.component_ids),
                }
                for m in session.messages
            ],
            "mounted_components": session.mounted_components,
            "scheduled_posts": [
                {
                    "post_id": p.post_id,
                    "scheduled_at_utc": p.scheduled_at_utc.isoformat(),
                    "platforms": list(p.platforms),
                    "channel_ids": list(p.channel_ids),
                    "excerpt": p.excerpt,
                }
                for p in session.scheduled_posts
            ],
        },
        separators=(",", ":"),
    )


def _deserialise(raw: str) -> ComposeSession:
    """Hydrate a `ComposeSession` from its stored JSON form."""
    data: dict[str, Any] = json.loads(raw)
    return ComposeSession(
        id=data["id"],
        user_id=UUID(data["user_id"]),
        workspace_id=UUID(data["workspace_id"]) if data.get("workspace_id") else None,
        status=SessionStatus(data.get("status", SessionStatus.IDLE.value)),
        created_at=datetime.fromisoformat(data["created_at"]),
        updated_at=datetime.fromisoformat(data["updated_at"]),
        messages=[
            ChatMessage(
                id=m["id"],
                role=m["role"],
                content=m["content"],
                created_at=datetime.fromisoformat(m["created_at"]),
                component_ids=list(m.get("component_ids", [])),
            )
            for m in data.get("messages", [])
        ],
        mounted_components=dict(data.get("mounted_components", {})),
        # Sessions saved before scheduling was recorded have no such key.
        scheduled_posts=[
            ScheduledPostRecord(
                post_id=p["post_id"],
                scheduled_at_utc=datetime.fromisoformat(p["scheduled_at_utc"]),
                platforms=list(p.get("platforms", [])),
                channel_ids=list(p.get("channel_ids", [])),
                excerpt=p.get("excerpt", ""),
            )
            for p in data.get("scheduled_posts", [])
        ],
    )


class RedisComposeSessionRepository(ComposeSessionRepositoryPort):
    """Stores compose sessions in Redis as JSON with a 24h TTL.

    The TTL is refreshed on every `save()` so an active conversation
    keeps living as long as the user keeps interacting.
    """

    def __init__(self, redis: Redis, *, ttl_seconds: int = _DEFAULT_TTL_SECONDS) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    async def get(self, session_id: str) -> ComposeSession | None:
        """Return the session or None if missing/expired."""
        raw = await self._redis.get(_key(session_id))
        if raw is None:
            return None
        try:
            return _deserialise(raw)
        except (KeyError, ValueError, TypeError) as exc:
            # Corrupt JSON — treat as missing so the user can start over.
            logger.warning(
                "compose.repo.deserialise_failed",
                session_id=session_id,
                error=str(exc),
            )
            return None

    async def save(self, session: ComposeSession) -> None:
        """Persist the session and refresh its TTL."""
        await self._redis.set(_key(session.id), _serialise(session), ex=self._ttl)

    async def delete(self, session_id: str) -> None:
        """Remove the session immediately (idempotent)."""
        await self._redis.delete(_key(session_id))

    async def acquire_turn(self, session_id: str, *, ttl_seconds: int) -> str | None:
        """Claim the session for one turn (``SET NX EX``)."""
        token = str(uuid4())
        claimed = await self._redis.set(
            f"{_TURN_KEY_PREFIX}{session_id}", token, nx=True, ex=ttl_seconds
        )
        return token if claimed else None

    async def release_turn(self, session_id: str, token: str) -> None:
        """Release the claim if it is still held by ``token``."""
        # redis-py types eval() as sync-or-async; on the asyncio client it is awaitable.
        release = self._redis.eval(_RELEASE_SCRIPT, 1, f"{_TURN_KEY_PREFIX}{session_id}", token)
        await cast(Awaitable[Any], release)
