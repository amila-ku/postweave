"""Stored post ``content`` format — Layer 1.

``Post.content`` is a per-platform dict (``{"twitter": {...}, ...}``). The
posts module also keeps bookkeeping under reserved keys that start with
``_`` (today only ``_target_channel_ids``), so the ORM shape stays
unchanged. Reserved keys must never reach clients and must never be
accepted from them: every read and write of ``content`` goes through the
helpers here.
"""

from __future__ import annotations

from uuid import UUID

from .exceptions import EmptyContentError, ReservedContentKeyError

RESERVED_PREFIX = "_"
TARGET_CHANNEL_IDS_KEY = "_target_channel_ids"


def public_content(content: dict | None) -> dict:
    """Return ``content`` without reserved keys: what clients may see."""
    return {k: v for k, v in (content or {}).items() if not k.startswith(RESERVED_PREFIX)}


def stored_target_channel_ids(content: dict | None) -> list[UUID]:
    """Return the target channel ids kept in ``content``, skipping bad values."""
    raw = (content or {}).get(TARGET_CHANNEL_IDS_KEY) or []
    ids: list[UUID] = []
    for value in raw if isinstance(raw, list) else []:
        try:
            ids.append(UUID(str(value)))
        except (TypeError, ValueError):
            continue
    return ids


def with_target_channel_ids(content: dict | None, target_ids: list[UUID]) -> dict:
    """Return a copy of ``content`` with the target channel ids stored in it."""
    stored = dict(content or {})
    stored[TARGET_CHANNEL_IDS_KEY] = [str(cid) for cid in target_ids]
    return stored


def has_platform_content(content: dict | None) -> bool:
    """Whether ``content`` has at least one non-empty platform variant."""
    return any(bool(v) for v in public_content(content).values())


def validate_client_content(content: dict | None) -> dict:
    """Check content sent by a client and return a copy of it.

    Raises:
        ReservedContentKeyError: If a key starts with ``_``.
        EmptyContentError: If there is no non-empty platform variant.
    """
    reserved = sorted(k for k in (content or {}) if k.startswith(RESERVED_PREFIX))
    if reserved:
        raise ReservedContentKeyError(
            f"Content keys starting with '{RESERVED_PREFIX}' are reserved: {', '.join(reserved)}"
        )
    if not has_platform_content(content):
        raise EmptyContentError("Post content cannot be empty")
    return dict(content or {})
