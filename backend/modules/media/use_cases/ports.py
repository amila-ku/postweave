"""Abstract output ports for the media module — Layer 2.

Use cases depend on these ABCs only. Concrete implementations live in
``interface_adapters/`` and are wired by FastAPI ``Depends()`` at runtime.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..entities.media_asset import MediaAsset


@dataclass(frozen=True)
class PresignedUpload:
    """Result of generating a presigned R2 upload URL.

    Attributes:
        url: The presigned HTTPS URL the client PUTs the binary file to.
        key: Object key inside the R2 bucket the upload targets.
        expires_at: UTC-aware expiry of the presigned URL.
        headers: Required request headers the client must send verbatim
            (e.g. ``Content-Type``).
    """

    url: str
    key: str
    expires_at: datetime
    headers: dict[str, str]


@dataclass(frozen=True)
class ObjectHead:
    """Subset of S3/R2 ``HEAD object`` metadata used on confirm.

    Attributes:
        exists: Whether the key was found in the bucket.
        size_bytes: The object's actual size in bytes (``None`` if missing).
        content_type: ``Content-Type`` recorded on the object.
    """

    exists: bool
    size_bytes: int | None
    content_type: str | None


class MediaRepository(ABC):
    """Persistence port for :class:`MediaAsset` aggregates."""

    @abstractmethod
    async def get_by_id(self, media_id: UUID) -> MediaAsset | None:
        """Return the active asset by id (filters ``deleted_at IS NULL``)."""

    @abstractmethod
    async def save(self, asset: MediaAsset) -> None:
        """Insert or update the given asset (caller controls transaction)."""

    @abstractmethod
    async def list_for_workspace(
        self,
        workspace_id: UUID,
        *,
        limit: int = 50,
        cursor: UUID | None = None,
    ) -> list[MediaAsset]:
        """Return the next ``limit`` non-deleted assets for the workspace.

        Cursor-based pagination keyed by asset id (assets are time-ordered).
        Pass the ``id`` of the last item from the previous page to fetch the
        next page; ``None`` returns the first page.
        """


class ObjectStoragePort(ABC):
    """Object storage operations the media module needs (ADR-004)."""

    @abstractmethod
    async def generate_presigned_upload_url(
        self,
        *,
        key: str,
        content_type: str,
        size_bytes: int,
        expires_in_seconds: int = 600,
    ) -> PresignedUpload:
        """Return a presigned PUT URL allowing the client to upload directly to R2."""

    @abstractmethod
    async def head_object(self, key: str) -> ObjectHead:
        """Return the head metadata for ``key`` (``exists=False`` if missing)."""

    @abstractmethod
    async def delete_object(self, key: str) -> None:
        """Best-effort delete the object identified by ``key``.

        Implementations must not raise on missing keys — deletion is idempotent.
        """
