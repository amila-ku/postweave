"""RequestUploadUrlUseCase — Layer 2.

Validates the requested MIME type and size, generates a presigned R2 PUT URL
and persists a PENDING :class:`MediaAsset` row. The client uploads directly
to R2 against the URL (avoiding API egress), then calls confirm.

Limits (ADR-004): images up to 20MB, videos up to 500MB.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.exceptions import (
    MediaTooLargeError,
    UnsupportedMimeTypeError,
)
from ..entities.media_asset import MediaAsset, MediaStatus
from .ports import MediaRepository, ObjectStoragePort, PresignedUpload

# ADR-004 size limits — fail fast at the API layer.
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 500 * 1024 * 1024

# Allowed MIME prefixes / values per platform requirements.
ALLOWED_IMAGE_MIME = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif"})
ALLOWED_VIDEO_MIME = frozenset({"video/mp4", "video/quicktime", "video/webm"})

# Extension hints used when generating R2 keys.
_MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
    "video/mp4": "mp4",
    "video/quicktime": "mov",
    "video/webm": "webm",
}

UPLOAD_URL_TTL_SECONDS = 600  # 10 minutes (ADR-004)


@dataclass
class RequestUploadUrlInput:
    """Input DTO for :class:`RequestUploadUrlUseCase`."""

    workspace_id: UUID
    uploaded_by: UUID
    filename: str
    content_type: str
    size_bytes: int


@dataclass
class RequestUploadUrlOutput:
    """Output DTO returned by :class:`RequestUploadUrlUseCase`."""

    asset_id: UUID
    upload_url: str
    key: str
    cdn_url: str
    expires_at: datetime
    headers: dict[str, str]


class RequestUploadUrlUseCase:
    """Validate the request, persist a PENDING asset, and return a presigned URL."""

    def __init__(
        self,
        media_repo: MediaRepository,
        storage: ObjectStoragePort,
        *,
        cdn_base_url: str,
    ) -> None:
        """Wire the use case with its persistence + storage ports.

        Args:
            media_repo: Persistence port for :class:`MediaAsset`.
            storage: Object storage port (R2 in production).
            cdn_base_url: Base CDN URL (no trailing slash) appended with the
                R2 key to build the public/signed CDN URL stored on the asset.
        """
        self._media_repo = media_repo
        self._storage = storage
        self._cdn_base = cdn_base_url.rstrip("/")

    async def execute(self, input_dto: RequestUploadUrlInput) -> RequestUploadUrlOutput:
        """Validate, persist a PENDING asset, return the presigned upload payload.

        Raises:
            UnsupportedMimeTypeError: If the MIME type is not allowed.
            MediaTooLargeError: If the declared size exceeds limits.
        """
        mime = input_dto.content_type.lower().strip()
        size = input_dto.size_bytes

        is_image = mime in ALLOWED_IMAGE_MIME
        is_video = mime in ALLOWED_VIDEO_MIME
        if not (is_image or is_video):
            raise UnsupportedMimeTypeError(
                f"Unsupported MIME type {mime!r}; allowed: "
                f"{sorted(ALLOWED_IMAGE_MIME | ALLOWED_VIDEO_MIME)}"
            )

        if size <= 0:
            raise MediaTooLargeError("size_bytes must be positive")
        limit = MAX_IMAGE_BYTES if is_image else MAX_VIDEO_BYTES
        if size > limit:
            raise MediaTooLargeError(f"size_bytes {size} exceeds limit {limit} for {mime}")

        asset_id = new_id()
        ext = _MIME_TO_EXT.get(mime, "bin")
        key = f"workspaces/{input_dto.workspace_id}/media/{asset_id}.{ext}"
        cdn_url = f"{self._cdn_base}/{key}" if self._cdn_base else key

        presigned: PresignedUpload = await self._storage.generate_presigned_upload_url(
            key=key,
            content_type=mime,
            size_bytes=size,
            expires_in_seconds=UPLOAD_URL_TTL_SECONDS,
        )

        asset = MediaAsset(
            id=asset_id,
            workspace_id=input_dto.workspace_id,
            uploaded_by=input_dto.uploaded_by,
            r2_key=key,
            cdn_url=cdn_url,
            mime_type=mime,
            file_size_bytes=size,
            status=MediaStatus.PENDING,
        )
        await self._media_repo.save(asset)

        return RequestUploadUrlOutput(
            asset_id=asset_id,
            upload_url=presigned.url,
            key=key,
            cdn_url=cdn_url,
            expires_at=presigned.expires_at,
            headers=dict(presigned.headers),
        )
