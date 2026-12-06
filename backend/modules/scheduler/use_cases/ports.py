"""Abstract output ports for the scheduler module — Layer 2.

Defines the cross-module publish contract — ``PublishResult`` and
``ChannelPublisherPort``. The channels module imports / re-exports these
so the scheduler can hand a ``post_channels`` row to the correct platform
gateway. **Do not change the field names or types** without coordinating
with the channels module.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class PublishResult:
    """Outcome of a single per-channel publish attempt.

    This is the contract the scheduler relies on.

    Attributes:
        success: Whether the publish succeeded.
        platform_post_id: ID the platform returned for the new post.
        platform_url: Public URL of the new post when available.
        error: Free-text reason on failure (``None`` on success).
        retry_after: Seconds to defer a retry by (e.g. on 429). ``None`` if
            the failure is permanent / not retriable / no hint was given.
    """

    success: bool
    platform_post_id: str | None = None
    platform_url: str | None = None
    error: str | None = None
    retry_after: int | None = None


class ChannelPublisherPort(ABC):
    """Per-platform publishing operation.

    The scheduler hands us a ``PostChannel`` row id; the implementation
    loads the post + channel, transforms content for its platform and
    publishes. The returned :class:`PublishResult` is what the scheduler
    writes back to the ``post_channels`` row.
    """

    @abstractmethod
    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Publish a single ``post_channels`` row.

        Args:
            post_channel_id: The ID of the ``post_channels`` row to publish.

        Returns:
            :class:`PublishResult` describing success or failure.
        """


class ChannelPublisherFactoryPort(ABC):
    """Lookup port that resolves the right :class:`ChannelPublisherPort` per platform."""

    @abstractmethod
    def get(self, platform: str) -> ChannelPublisherPort:
        """Return the publisher implementation for ``platform``.

        Args:
            platform: One of ``"instagram"``, ``"facebook"``, ``"tiktok"``,
                ``"twitter"`` — matches ``Channel.platform``.

        Returns:
            A :class:`ChannelPublisherPort` ready to publish.
        """


class ChannelPlatformLookupPort(ABC):
    """Read-only lookup from ``channel_id`` to its ``platform`` string.

    Scheduler needs the platform to pick the right publisher but does not
    need full channel state — that's the publisher's job. Keeping this
    narrow port avoids dragging the channels module's full ``ChannelRepository``
    into the scheduler's use-case layer.
    """

    @abstractmethod
    async def get_platform(self, channel_id: UUID) -> str | None:
        """Return the platform string for the given channel, or ``None``."""
