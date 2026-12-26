"""Per-platform publishing rules — Layer 1.

Pure functions that decide whether post text and media can go to a set of
platforms. They hold no I/O; callers pass in what they looked up.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

from shared.platforms import PLATFORM_CHAR_LIMITS, SUPPORTED_PLATFORMS
from shared.platforms import platform_label as label

from .exceptions import (
    ContentTooLongError,
    EmptyContentError,
    MediaNotAttachableError,
    UnsupportedPlatformError,
)

MEDIA_REQUIRED_PLATFORMS: frozenset[str] = frozenset({"instagram", "tiktok"})
"""Platforms that reject posts without at least one image or video."""


# X counts each URL as 23 characters and anything outside these code point
# ranges (most emoji, CJK) as 2 — the published twitter-text v3 rules.
_X_URL_LENGTH = 23
_X_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_X_LIGHT_RANGES = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))


def _x_weight(char: str) -> int:
    code = ord(char)
    return 1 if any(lo <= code <= hi for lo, hi in _X_LIGHT_RANGES) else 2


def weighted_length(platform: str, text: str) -> int:
    """Return ``text``'s length as ``platform`` counts it against its limit.

    For X this follows its weighting, erring long: a URL counts as at least 23,
    and every emoji code point counts 2 even where X would count the sequence
    as 2 overall. Other platforms count code points.
    """
    if platform != "twitter":
        return len(text)
    total = 0
    pos = 0
    for match in _X_URL.finditer(text):
        total += sum(_x_weight(c) for c in text[pos : match.start()])
        total += max(_X_URL_LENGTH, len(match.group()))
        pos = match.end()
    return total + sum(_x_weight(c) for c in text[pos:])


@dataclass(frozen=True)
class PostableMedia:
    """The facts about a media asset needed to decide if it can be attached."""

    id: UUID
    workspace_id: UUID
    is_ready: bool


def normalize_platforms(platforms: list[str]) -> list[str]:
    """Lowercase, de-duplicate (keeping order) and check the requested platforms.

    Raises:
        UnsupportedPlatformError: If the list is empty or names an unknown platform.
    """
    result: list[str] = []
    for raw in platforms:
        platform = raw.strip().lower()
        if platform not in SUPPORTED_PLATFORMS:
            raise UnsupportedPlatformError(
                f"'{raw}' is not a supported platform. "
                f"Use one of: {', '.join(SUPPORTED_PLATFORMS)}."
            )
        if platform not in result:
            result.append(platform)
    if not result:
        raise UnsupportedPlatformError("Choose at least one platform to post to.")
    return result


def normalize_text(text: str) -> str:
    """Return ``text`` in NFC form with ``\\r\\n`` line endings collapsed and trimmed."""
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n")).strip()


def build_platform_texts(
    platforms: list[str], text: str, overrides: dict[str, str]
) -> dict[str, str]:
    """Return the final text for each platform, checking emptiness and limits.

    Args:
        platforms: Normalized target platforms.
        text: Default text used where no override is given.
        overrides: Per-platform text; keys must be among ``platforms``.

    Raises:
        UnsupportedPlatformError: If an override names a platform not targeted.
        EmptyContentError: If a platform would get empty text.
        ContentTooLongError: Listing every platform over its limit.
    """
    stray = sorted(set(overrides) - set(platforms))
    if stray:
        raise UnsupportedPlatformError(
            f"Text was given for {', '.join(label(p) for p in stray)}, "
            "which is not among the platforms being posted to."
        )

    texts: dict[str, str] = {}
    too_long: list[str] = []
    for platform in platforms:
        final = normalize_text(overrides.get(platform) or text)
        if not final:
            raise EmptyContentError(f"The {label(platform)} post has no text.")
        limit = PLATFORM_CHAR_LIMITS[platform]
        length = weighted_length(platform, final)
        if length > limit:
            too_long.append(f"{label(platform)} is {length} characters (limit {limit})")
        texts[platform] = final
    if too_long:
        raise ContentTooLongError("The text is too long: " + "; ".join(too_long) + ".")
    return texts


def dedupe_ids(ids: list[UUID]) -> list[UUID]:
    """Return ``ids`` without duplicates, keeping first-seen order."""
    return list(dict.fromkeys(ids))


def check_media_required(platforms: list[str], media_ids: list[UUID]) -> None:
    """Fail if a platform that needs media is targeted without any.

    Raises:
        MediaNotAttachableError: Naming the platforms that need media.
    """
    if media_ids:
        return
    needing = [label(p) for p in platforms if p in MEDIA_REQUIRED_PLATFORMS]
    if needing:
        raise MediaNotAttachableError(
            f"{' and '.join(needing)} posts need at least one image or video. Attach media first."
        )


def check_media(workspace_id: UUID, requested: list[UUID], found: list[PostableMedia]) -> None:
    """Check every requested asset exists in the workspace and is ready.

    A missing asset and one from another workspace get the same message, so
    the error reveals nothing about other workspaces.

    Raises:
        MediaNotAttachableError: Listing every asset that can't be attached.
    """
    by_id = {m.id: m for m in found if m.workspace_id == workspace_id}
    missing = [str(mid) for mid in requested if mid not in by_id]
    not_ready = [str(mid) for mid in requested if mid in by_id and not by_id[mid].is_ready]
    problems: list[str] = []
    if missing:
        problems.append(f"not found in this workspace: {', '.join(missing)}")
    if not_ready:
        problems.append(f"still processing or failed to upload: {', '.join(not_ready)}")
    if problems:
        raise MediaNotAttachableError("Some media can't be attached — " + "; ".join(problems) + ".")
