"""DeleteMediaUseCase — Layer 2.

Soft-deletes the media asset (ADR-009). The R2 object is not removed inline
— the nightly purge job hard-deletes the row and clears the object after
the grace period.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import MediaNotFoundError
from .ports import MediaRepository


@dataclass
class DeleteMediaInput:
    """Input DTO for :class:`DeleteMediaUseCase`."""

    asset_id: UUID


@dataclass
class DeleteMediaOutput:
    """Output DTO returned by :class:`DeleteMediaUseCase`."""

    asset_id: UUID
    deleted: bool


class DeleteMediaUseCase:
    """Soft-delete a media asset row."""

    def __init__(self, media_repo: MediaRepository) -> None:
        """Wire the use case with its persistence port."""
        self._media_repo = media_repo

    async def execute(self, input_dto: DeleteMediaInput) -> DeleteMediaOutput:
        """Soft-delete the asset.

        Raises:
            MediaNotFoundError: If the asset is missing or already deleted.
        """
        asset = await self._media_repo.get_by_id(input_dto.asset_id)
        if asset is None:
            raise MediaNotFoundError(f"Media asset {input_dto.asset_id} not found")
        asset.soft_delete()
        await self._media_repo.save(asset)
        return DeleteMediaOutput(asset_id=asset.id, deleted=True)
