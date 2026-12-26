"""Post aggregate root — Layer 1.

Pure Python. No imports from layers 2, 3, or 4. ``scheduled_at_utc`` is always
a UTC-aware ``datetime`` per ADR-008.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from uuid import UUID

from .exceptions import (
    EmptyContentError,
    PostNotDraftError,
    PostNotScheduledError,
    ScheduledTimeInPastError,
)
from .post_content import has_platform_content


class PostStatus(str, Enum):
    """Lifecycle status of a :class:`Post`.

    Transitions enforced by entity methods:
        DRAFT     -> SCHEDULED (via :meth:`Post.schedule`)
        SCHEDULED -> DRAFT (via :meth:`Post.unschedule`)
        SCHEDULED -> PUBLISHING (via :meth:`Post.mark_publishing`)
        PUBLISHING -> PUBLISHED (via :meth:`Post.mark_published`)
        PUBLISHING -> FAILED (via :meth:`Post.mark_failed`)
    """

    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


@dataclass
class Post:
    """A post aggregate root.

    Attributes:
        id: Time-ordered UUID primary key.
        workspace_id: Owning workspace.
        created_by: User who authored the post.
        content: Per-platform content variants, keyed by platform string
            (e.g. ``{"instagram": {...}, "twitter": {...}}``).
        status: Current lifecycle status.
        scheduled_at_utc: UTC-aware scheduled publish time, or ``None`` for
            drafts.
        user_timezone: IANA timezone string captured at scheduling time
            (ADR-008). Display-only — never used for scheduling logic.
        created_at: Creation timestamp (UTC-aware).
        updated_at: Last modification timestamp (UTC-aware).
        deleted_at: Soft-delete marker (UTC-aware).
    """

    id: UUID
    workspace_id: UUID
    created_by: UUID
    content: dict = field(default_factory=dict)
    status: PostStatus = PostStatus.DRAFT
    scheduled_at_utc: datetime | None = None
    user_timezone: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None

    @property
    def is_deleted(self) -> bool:
        """Return ``True`` if the post has been soft-deleted."""
        return self.deleted_at is not None

    def _touch(self) -> None:
        """Bump ``updated_at`` to ``datetime.now(UTC)``."""
        self.updated_at = datetime.now(UTC)

    def schedule(self, at_utc: datetime, user_timezone: str) -> None:
        """Transition DRAFT -> SCHEDULED.

        Args:
            at_utc: UTC-aware publish time (must be strictly in the future).
            user_timezone: IANA timezone string for display (ADR-008).

        Raises:
            PostNotDraftError: If the post is not currently DRAFT.
            ScheduledTimeInPastError: If ``at_utc`` is not strictly in the future.
            EmptyContentError: If ``content`` is empty.
            ValueError: If ``at_utc`` is naive or non-UTC.
        """
        if self.status != PostStatus.DRAFT:
            raise PostNotDraftError(
                f"Post {self.id} is in status {self.status.value}, cannot schedule"
            )
        if not has_platform_content(self.content):
            raise EmptyContentError(f"Post {self.id} has no content to publish")
        if at_utc.tzinfo is None:
            raise ValueError("scheduled_at_utc must be timezone-aware")
        offset = at_utc.tzinfo.utcoffset(at_utc)
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("scheduled_at_utc must be UTC (offset must be zero)")

        now = datetime.now(UTC)
        if at_utc <= now:
            raise ScheduledTimeInPastError(
                f"The scheduled time ({at_utc.isoformat(timespec='minutes')}) is in the past. "
                "Choose a time in the future."
            )

        self.status = PostStatus.SCHEDULED
        self.scheduled_at_utc = at_utc
        self.user_timezone = user_timezone
        self._touch()

    def unschedule(self) -> None:
        """Transition SCHEDULED -> DRAFT, clearing scheduled fields.

        Raises:
            PostNotScheduledError: If the post is not currently SCHEDULED.
        """
        if self.status != PostStatus.SCHEDULED:
            raise PostNotScheduledError(
                f"Post {self.id} is in status {self.status.value}, cannot unschedule"
            )
        self.status = PostStatus.DRAFT
        self.scheduled_at_utc = None
        self.user_timezone = None
        self._touch()

    def mark_publishing(self) -> None:
        """Transition SCHEDULED -> PUBLISHING (idempotent if already PUBLISHING).

        Called by the scheduler worker before fanning out to channel adapters.

        Raises:
            PostNotScheduledError: If the post is not SCHEDULED or PUBLISHING.
        """
        if self.status == PostStatus.PUBLISHING:
            return
        if self.status != PostStatus.SCHEDULED:
            raise PostNotScheduledError(
                f"Post {self.id} is in status {self.status.value}, cannot mark publishing"
            )
        self.status = PostStatus.PUBLISHING
        self._touch()

    def mark_published(self) -> None:
        """Transition PUBLISHING -> PUBLISHED (idempotent if already PUBLISHED).

        Raises:
            PostNotScheduledError: If the post is not currently PUBLISHING.
        """
        if self.status == PostStatus.PUBLISHED:
            return
        if self.status != PostStatus.PUBLISHING:
            raise PostNotScheduledError(
                f"Post {self.id} is in status {self.status.value}, cannot mark published"
            )
        self.status = PostStatus.PUBLISHED
        self._touch()

    def mark_failed(self) -> None:
        """Transition PUBLISHING -> FAILED (idempotent if already FAILED).

        Raises:
            PostNotScheduledError: If the post is not currently PUBLISHING.
        """
        if self.status == PostStatus.FAILED:
            return
        if self.status != PostStatus.PUBLISHING:
            raise PostNotScheduledError(
                f"Post {self.id} is in status {self.status.value}, cannot mark failed"
            )
        self.status = PostStatus.FAILED
        self._touch()

    def soft_delete(self) -> None:
        """Mark this post soft-deleted (sets ``deleted_at`` to now)."""
        now = datetime.now(UTC)
        self.deleted_at = now
        self.updated_at = now
