"""Presenters — Layer 3.

Pydantic request schemas + response schemas + DTO-to-response mappers.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..entities.media_asset import MediaStatus
from ..use_cases.confirm_upload import ConfirmUploadOutput
from ..use_cases.delete_media import DeleteMediaOutput
from ..use_cases.list_media import ListMediaOutput
from ..use_cases.request_upload_url import RequestUploadUrlOutput

# ---- Request schemas --------------------------------------------------------


class RequestUploadUrlRequest(BaseModel):
    """Body for ``POST /media/upload-url``."""

    filename: str = Field(min_length=1, max_length=512)
    content_type: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(gt=0, le=500 * 1024 * 1024)


class ConfirmUploadRequest(BaseModel):
    """Body for ``POST /media/{id}/confirm``."""

    width_px: int | None = Field(default=None, ge=1, le=20000)
    height_px: int | None = Field(default=None, ge=1, le=20000)
    duration_seconds: float | None = Field(default=None, ge=0.0)


# ---- Response schemas --------------------------------------------------------


class UploadUrlResponse(BaseModel):
    """HTTP response body for ``POST /media/upload-url``."""

    asset_id: UUID
    upload_url: str
    key: str
    cdn_url: str
    expires_at: datetime
    headers: dict[str, str]


class MediaAssetResponse(BaseModel):
    """HTTP response body for a single media asset projection."""

    model_config = ConfigDict(from_attributes=True)

    asset_id: UUID
    cdn_url: str
    mime_type: str
    file_size_bytes: int
    width_px: int | None = None
    height_px: int | None = None
    duration_seconds: float | None = None
    status: MediaStatus
    created_at: datetime | None = None


class ConfirmUploadResponse(BaseModel):
    """HTTP response body for ``POST /media/{id}/confirm``."""

    asset_id: UUID
    status: MediaStatus
    cdn_url: str
    r2_key: str
    file_size_bytes: int


class MediaListResponse(BaseModel):
    """HTTP response body for ``GET /media``."""

    items: list[MediaAssetResponse]
    next_cursor: UUID | None = None


class DeleteMediaResponse(BaseModel):
    """HTTP response body for ``DELETE /media/{id}``."""

    asset_id: UUID
    deleted: bool


# ---- Presenter -------------------------------------------------------------


class MediaPresenter:
    """Static helpers mapping output DTOs to response models."""

    @staticmethod
    def upload_url(output: RequestUploadUrlOutput) -> UploadUrlResponse:
        """Translate :class:`RequestUploadUrlOutput` to :class:`UploadUrlResponse`."""
        return UploadUrlResponse(
            asset_id=output.asset_id,
            upload_url=output.upload_url,
            key=output.key,
            cdn_url=output.cdn_url,
            expires_at=output.expires_at,
            headers=output.headers,
        )

    @staticmethod
    def confirmed(output: ConfirmUploadOutput) -> ConfirmUploadResponse:
        """Translate :class:`ConfirmUploadOutput` to :class:`ConfirmUploadResponse`."""
        return ConfirmUploadResponse(
            asset_id=output.asset_id,
            status=output.status,
            cdn_url=output.cdn_url,
            r2_key=output.r2_key,
            file_size_bytes=output.file_size_bytes,
        )

    @staticmethod
    def listing(output: ListMediaOutput) -> MediaListResponse:
        """Translate :class:`ListMediaOutput` to :class:`MediaListResponse`."""
        return MediaListResponse(
            items=[
                MediaAssetResponse(
                    asset_id=i.asset_id,
                    cdn_url=i.cdn_url,
                    mime_type=i.mime_type,
                    file_size_bytes=i.file_size_bytes,
                    width_px=i.width_px,
                    height_px=i.height_px,
                    duration_seconds=i.duration_seconds,
                    status=i.status,
                    created_at=i.created_at,
                )
                for i in output.items
            ],
            next_cursor=output.next_cursor,
        )

    @staticmethod
    def deleted(output: DeleteMediaOutput) -> DeleteMediaResponse:
        """Translate :class:`DeleteMediaOutput` to :class:`DeleteMediaResponse`."""
        return DeleteMediaResponse(asset_id=output.asset_id, deleted=output.deleted)
