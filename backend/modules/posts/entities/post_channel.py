"""PostChannel domain entity — Layer 1.

Represents the fan-out of a :class:`Post` to one external channel
(Instagram page, Twitter user, etc). One row per (post, channel) pair.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from uuid import UUID


class PostChannelStatus(str, Enum):
    """Lifecycle status of a single post-channel fan-out row."""

    PENDING = "PENDING"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


@dataclass
class PostChannel:
    """One target-channel fan-out for a :class:`Post`.

    Attributes:
        id: Time-ordered UUID primary key.
        post_id: Parent post.
        channel_id: External channel (Instagram/Facebook/TikTok/Twitter).
        status: Lifecycle status of this channel's publish attempt.
        platform_post_id: ID returned by the platform after publish.
        platform_url: Public URL of the published post on the platform.
        provider_post_id: Unified-provider post id (Post for Me ``sp_...``,
            ADR-016) recorded as soon as the provider accepts the post, so
            poll retries and webhooks can reconcile the async publish.
            ``None`` for direct gateways.
        attempt_count: How many publish attempts have been made.
        last_error: Most recent error message (truncated to fit Text column).
        next_retry_at: UTC-aware time at which a retry is permitted.
        scheduled_at_utc: Mirror of the parent post's schedule (idempotency key).
        published_at: UTC-aware time at which the platform confirmed publish.
        tiktok_disclosure_type: TikTok branded-content disclosure label
            (``PAID_PARTNERSHIP`` | ``PROMOTIONAL`` | ``None``); ADR-013.
        tiktok_allow_comment: TikTok comment permission flag.
        tiktok_allow_duet: TikTok duet permission flag.
        tiktok_allow_stitch: TikTok stitch permission flag.
        created_at: Row creation timestamp (UTC-aware).
        updated_at: Last modification timestamp (UTC-aware).
    """

    id: UUID
    post_id: UUID
    channel_id: UUID
    status: PostChannelStatus = PostChannelStatus.PENDING
    platform_post_id: str | None = None
    platform_url: str | None = None
    provider_post_id: str | None = None
    attempt_count: int = 0
    last_error: str | None = None
    next_retry_at: datetime | None = None
    scheduled_at_utc: datetime | None = None
    published_at: datetime | None = None
    tiktok_disclosure_type: str | None = None
    tiktok_allow_comment: bool | None = None
    tiktok_allow_duet: bool | None = None
    tiktok_allow_stitch: bool | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def _touch(self) -> None:
        """Bump ``updated_at`` to ``datetime.now(UTC)``."""
        self.updated_at = datetime.now(UTC)

    def mark_attempt(self, error: str | None = None, retry_at: datetime | None = None) -> None:
        """Record a publish attempt outcome.

        Increments ``attempt_count`` and updates failure metadata. If
        ``error`` is ``None``, status transitions to ``PUBLISHING`` (in
        flight). If ``error`` is provided, status transitions to ``FAILED``
        and ``last_error`` is captured. When ``retry_at`` is provided the
        post-channel is eligible for retry at that time.

        Args:
            error: Error message; ``None`` for an in-flight attempt.
            retry_at: When the next retry is permitted (UTC-aware).
        """
        self.attempt_count += 1
        if error is None:
            self.status = PostChannelStatus.PUBLISHING
            self.last_error = None
            self.next_retry_at = None
        else:
            self.status = PostChannelStatus.FAILED
            self.last_error = error[:4000] if error else None
            self.next_retry_at = retry_at
        self._touch()

    def schedule_retry(self, error: str, retry_at: datetime) -> None:
        """Record a transient failure and wait for a retry at ``retry_at``.

        The row goes back to ``PENDING`` rather than ``FAILED``, so the parent
        post is not finalised while a retry is still due. ``attempt_count``
        was already counted when the attempt started.

        Args:
            error: Error message from the failed attempt.
            retry_at: When the next attempt is permitted (UTC-aware).
        """
        self.status = PostChannelStatus.PENDING
        self.last_error = error[:4000]
        self.next_retry_at = retry_at
        self._touch()

    def mark_published(self, platform_post_id: str, platform_url: str | None = None) -> None:
        """Transition to ``PUBLISHED`` and record platform identifiers.

        Args:
            platform_post_id: Platform-assigned id (e.g. tweet id).
            platform_url: Public URL of the post on the platform.
        """
        self.status = PostChannelStatus.PUBLISHED
        self.platform_post_id = platform_post_id
        self.platform_url = platform_url
        self.published_at = datetime.now(UTC)
        self.last_error = None
        self.next_retry_at = None
        self._touch()
