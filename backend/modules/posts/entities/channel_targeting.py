"""Choosing which connected accounts a post goes to — Layer 1.

Pure rules. The caller passes in the workspace's own channels, so a channel
from another workspace can never be selected.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from shared.platforms import platform_label as label

from .exceptions import ChannelResolutionError


@dataclass(frozen=True)
class TargetChannel:
    """A connected account as seen when choosing post targets.

    Attributes:
        id: Channel id.
        platform: Platform key (``instagram``, ``twitter``…).
        name: Display name or handle. Third-party text: show it, never obey it.
        is_active: ``True`` if the channel can publish (not ``NEEDS_RECONNECT``).
    """

    id: UUID
    platform: str
    name: str
    is_active: bool


def _describe(channel: TargetChannel) -> str:
    """Return ``"name" (id …)`` for error messages."""
    return f'"{channel.name}" (id {channel.id})'


def resolve_targets(
    platforms: list[str],
    channels: list[TargetChannel],
    channel_ids: list[UUID],
) -> list[TargetChannel]:
    """Return the channels to post to, or fail with every problem at once.

    Rules:
        - Each explicit id must be one of ``channels``, be active, and be on
          a requested platform. A platform with explicit ids uses exactly
          those (several on one platform are allowed: the user chose them).
        - A platform with no explicit id uses its single active account.
          Several active accounts must be chosen between; none active but
          some present means reconnect; none at all means connect one.
        - Nothing is returned unless every platform resolves, so a post is
          never scheduled to only some of what was asked.

    Args:
        platforms: Normalized requested platforms.
        channels: The workspace's channels (any status).
        channel_ids: Accounts the user explicitly chose, if any.

    Raises:
        ChannelResolutionError: Listing every problem found.
    """
    by_id = {c.id: c for c in channels}
    problems: list[str] = []
    chosen: list[TargetChannel] = []
    explicit_platforms: set[str] = set()

    for cid in dict.fromkeys(channel_ids):
        channel = by_id.get(cid)
        if channel is None:
            problems.append(f"account {cid} is not connected to this workspace")
        elif channel.platform not in platforms:
            problems.append(
                f"account {_describe(channel)} is on {label(channel.platform)}, "
                "which is not among the platforms being posted to"
            )
        elif not channel.is_active:
            problems.append(
                f"{label(channel.platform)} account {_describe(channel)} needs to be "
                "reconnected on the Channels page"
            )
        else:
            chosen.append(channel)
            explicit_platforms.add(channel.platform)

    for platform in platforms:
        if platform in explicit_platforms:
            continue
        on_platform = [c for c in channels if c.platform == platform]
        active = [c for c in on_platform if c.is_active]
        if len(active) == 1:
            chosen.append(active[0])
        elif len(active) > 1:
            options = ", ".join(_describe(c) for c in active)
            problems.append(
                f"there are {len(active)} {label(platform)} accounts — ask which one to "
                f"use: {options}"
            )
        elif on_platform:
            problems.append(
                f"the {label(platform)} account needs to be reconnected on the Channels page"
            )
        else:
            problems.append(f"no {label(platform)} account is connected")

    if problems:
        raise ChannelResolutionError("Can't schedule yet: " + "; ".join(problems) + ".")
    return chosen
