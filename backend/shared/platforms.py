"""Social platforms the product supports, and facts about each.

Stdlib-only shared kernel: any module (and any layer) may import it. Keep
in step with ``frontend/src/types/platform.ts``.
"""

from __future__ import annotations

SUPPORTED_PLATFORMS: tuple[str, ...] = ("instagram", "facebook", "tiktok", "twitter")
"""Platforms a post may target (Phase 1)."""

PLATFORM_LABELS: dict[str, str] = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "tiktok": "TikTok",
    "twitter": "X",
}
"""User-facing platform names."""

PLATFORM_CHAR_LIMITS: dict[str, int] = {
    "instagram": 2200,
    "facebook": 63206,
    "tiktok": 2200,
    "twitter": 280,
}
"""Maximum post text length per platform.

X counts some characters (URLs, emoji, CJK) with weights, so a text within
this limit can still be rejected at publish time.
"""


def platform_label(platform: str) -> str:
    """Return the user-facing name of ``platform`` (the key itself if unknown)."""
    return PLATFORM_LABELS.get(platform, platform)
