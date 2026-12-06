"""ListMediaUseCase — Layer 2.

Paginated read of non-deleted media assets for the workspace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..entities.media_asset import MediaStatus
from .ports import MediaRepository


@dataclass
class ListMediaInput:
    """Input DTO for :class:`ListMediaUseCase`."""

    workspace_id: UUID
    limit: int = 50
    cursor: UUID | None = None


@dataclass
class MediaListItem:
    """Read-model projection of a media asset for listing endpoints."""

    asset_id: UUID
    cdn_url: str
    mime_type: str
    file_size_bytes: int
    width_px: int | None
    height_px: int | None
    duration_seconds: float | None
    status: MediaStatus
    created_at: datetime | None


@dataclass
class ListMediaOutput:
    """Output DTO returned by :class:`ListMediaUseCase`."""

    items: list[MediaListItem] = field(default_factory=list)
    next_cursor: UUID | None = None


class ListMediaUseCase:
    """Return a page of non-deleted media for the workspace."""

    def __init__(self, media_repo: MediaRepository) -> None:
        """Wire the use case with its persistence port."""
        self._media_repo = media_repo

    async def execute(self, input_dto: ListMediaInput) -> ListMediaOutput:
        """Return the next page of assets.

        Raises:
            ValueError: If ``limit`` is non-positive or above 200.
        """
        if input_dto.limit <= 0 or input_dto.limit > 200:
            raise ValueError("limit must be between 1 and 200")

        assets = await self._media_repo.list_for_workspace(
            input_dto.workspace_id,
            limit=input_dto.limit,
            cursor=input_dto.cursor,
        )

        items = [
            MediaListItem(
                asset_id=a.id,
                cdn_url=a.cdn_url,
                mime_type=a.mime_type,
                file_size_bytes=a.file_size_bytes,
                width_px=a.width_px,
                height_px=a.height_px,
                duration_seconds=a.duration_seconds,
                status=a.status,
                created_at=a.created_at,
            )
            for a in assets
        ]
        next_cursor = items[-1].asset_id if len(items) == input_dto.limit else None
        return ListMediaOutput(items=items, next_cursor=next_cursor)
