"""MediaAsset aggregate root — Layer 1.

Pure Python. No imports from layers 2, 3, or 4. Mirrors the ORM columns
defined in ``frameworks/orm_models.py`` (ADR-004).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from uuid import UUID


class MediaStatus(str, Enum):
    """Lifecycle status of a :class:`MediaAsset`.

    Transitions:
        PENDING -> READY  (via :meth:`MediaAsset.mark_ready`)
        PENDING -> FAILED (via :meth:`MediaAsset.mark_failed`)
    """

    PENDING = "PENDING"
    READY = "READY"
    FAILED = "FAILED"


@dataclass
class MediaAsset:
    """A user-uploaded media asset (image or video) stored in Cloudflare R2.

    Attributes:
        id: Time-ordered UUID primary key.
        workspace_id: Owning workspace.
        uploaded_by: User who initiated the upload.
        r2_key: Object key inside the configured R2 bucket.
        cdn_url: Public or signed CDN URL for delivery.
        mime_type: IANA media type as reported by the client.
        file_size_bytes: Size declared at upload-url issuance.
        width_px: Pixel width (filled on confirm via probing).
        height_px: Pixel height.
        duration_seconds: For video only.
        status: Lifecycle status.
        created_at: Creation timestamp (UTC-aware).
        updated_at: Last modification timestamp (UTC-aware).
        deleted_at: Soft-delete marker (UTC-aware).
    """

    id: UUID
    workspace_id: UUID
    uploaded_by: UUID
    r2_key: str
    cdn_url: str
    mime_type: str
    file_size_bytes: int
    width_px: int | None = None
    height_px: int | None = None
    duration_seconds: float | None = None
    status: MediaStatus = MediaStatus.PENDING
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None

    @property
    def is_deleted(self) -> bool:
        """Return ``True`` if the asset has been soft-deleted."""
        return self.deleted_at is not None

    def _touch(self) -> None:
        """Bump ``updated_at`` to ``datetime.now(UTC)``."""
        self.updated_at = datetime.now(UTC)

    def mark_ready(
        self,
        *,
        width: int | None = None,
        height: int | None = None,
        duration: float | None = None,
    ) -> None:
        """Transition PENDING -> READY and capture probed metadata.

        Args:
            width: Pixel width (images / videos).
            height: Pixel height.
            duration: Duration in seconds (video only).
        """
        self.status = MediaStatus.READY
        if width is not None:
            self.width_px = width
        if height is not None:
            self.height_px = height
        if duration is not None:
            self.duration_seconds = duration
        self._touch()

    def mark_failed(self) -> None:
        """Transition to FAILED — confirm could not verify the object."""
        self.status = MediaStatus.FAILED
        self._touch()

    def soft_delete(self) -> None:
        """Mark this asset soft-deleted (sets ``deleted_at`` to now)."""
        now = datetime.now(UTC)
        self.deleted_at = now
        self.updated_at = now
