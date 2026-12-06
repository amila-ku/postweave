"""Workspace domain entity — Layer 1.

Pure Python. No imports from layers 2, 3, or 4.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID


@dataclass
class Workspace:
    """A tenant container owning channels, posts, members.

    Soft-delete fields (`deleted_at`, `deletion_scheduled_at`) implement the
    grace-period pattern from ADR-009. `default_timezone` is an IANA tz string
    per ADR-008 (e.g. ``"Asia/Colombo"``); defaults to ``"UTC"``.

    Attributes:
        id: Time-ordered UUID primary key.
        name: Human-readable workspace name.
        slug: URL-safe unique identifier.
        owner_id: User who owns the workspace.
        default_timezone: IANA timezone string applied to new posts when no
            user-supplied tz is provided.
        created_at: Creation timestamp (UTC).
        deleted_at: Soft-delete marker; ``None`` while active.
        deletion_scheduled_at: Hard-delete due-date; ``None`` while active.
    """

    id: UUID
    name: str
    slug: str
    owner_id: UUID
    default_timezone: str = "UTC"
    created_at: datetime | None = None
    deleted_at: datetime | None = None
    deletion_scheduled_at: datetime | None = None

    def schedule_deletion(self, grace_period_days: int = 30) -> None:
        """Mark the workspace soft-deleted and schedule a hard purge.

        Sets both ``deleted_at`` (immediate soft-delete — user-visible
        deletion done) and ``deletion_scheduled_at`` (when the nightly
        GDPR purge worker will hard-delete). Per ADR-009 the default
        grace period is 30 days.

        Args:
            grace_period_days: Number of days before the row becomes
                eligible for hard deletion.
        """
        now = datetime.now(UTC)
        self.deleted_at = now
        self.deletion_scheduled_at = now + timedelta(days=grace_period_days)

    @property
    def is_deleted(self) -> bool:
        """Return ``True`` if the workspace has been soft-deleted."""
        return self.deleted_at is not None
