"""ConfirmUploadUseCase — Layer 2.

Called by the client after a successful direct R2 upload. Confirms the
object actually exists in the bucket (HEAD), then transitions the asset
from PENDING to READY.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import (
    MediaNotFoundError,
    MediaUploadIncompleteError,
)
from ..entities.media_asset import MediaStatus
from .ports import MediaRepository, ObjectStoragePort


@dataclass
class ConfirmUploadInput:
    """Input DTO for :class:`ConfirmUploadUseCase`."""

    asset_id: UUID
    width_px: int | None = None
    height_px: int | None = None
    duration_seconds: float | None = None


@dataclass
class ConfirmUploadOutput:
    """Output DTO returned by :class:`ConfirmUploadUseCase`."""

    asset_id: UUID
    status: MediaStatus
    cdn_url: str
    r2_key: str
    file_size_bytes: int


class ConfirmUploadUseCase:
    """Verify the R2 upload completed and mark the asset READY."""

    def __init__(
        self,
        media_repo: MediaRepository,
        storage: ObjectStoragePort,
    ) -> None:
        """Wire the use case with its persistence + storage ports."""
        self._media_repo = media_repo
        self._storage = storage

    async def execute(self, input_dto: ConfirmUploadInput) -> ConfirmUploadOutput:
        """Confirm the upload and transition the asset to READY.

        Raises:
            MediaNotFoundError: If the asset does not exist or is deleted.
            MediaUploadIncompleteError: If the object is missing from R2.
        """
        asset = await self._media_repo.get_by_id(input_dto.asset_id)
        if asset is None:
            raise MediaNotFoundError(f"Media asset {input_dto.asset_id} not found")

        head = await self._storage.head_object(asset.r2_key)
        if not head.exists:
            asset.mark_failed()
            await self._media_repo.save(asset)
            raise MediaUploadIncompleteError(f"Object {asset.r2_key} not found in storage")

        if head.size_bytes is not None:
            asset.file_size_bytes = head.size_bytes
        asset.mark_ready(
            width=input_dto.width_px,
            height=input_dto.height_px,
            duration=input_dto.duration_seconds,
        )
        await self._media_repo.save(asset)

        return ConfirmUploadOutput(
            asset_id=asset.id,
            status=asset.status,
            cdn_url=asset.cdn_url,
            r2_key=asset.r2_key,
            file_size_bytes=asset.file_size_bytes,
        )
