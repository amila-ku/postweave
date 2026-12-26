"""IANA timezone lookup with a safe fallback (stdlib-only shared kernel)."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC_ZONE = ZoneInfo("UTC")


def resolve_zone(name: str | None) -> ZoneInfo:
    """Return the zone named ``name``, or UTC if it is empty or unknown.

    Callers that must notice the fallback compare ``resolve_zone(name).key``
    with ``name``.
    """
    if not name:
        return UTC_ZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC_ZONE
