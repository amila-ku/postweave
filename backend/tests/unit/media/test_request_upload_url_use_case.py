"""Unit tests for :class:`RequestUploadUrlUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.media.entities.exceptions import (
    MediaTooLargeError,
    UnsupportedMimeTypeError,
)
from modules.media.entities.media_asset import MediaStatus
from modules.media.use_cases.ports import PresignedUpload
from modules.media.use_cases.request_upload_url import (
    MAX_IMAGE_BYTES,
    MAX_VIDEO_BYTES,
    RequestUploadUrlInput,
    RequestUploadUrlUseCase,
)


def _make_use_case() -> tuple[RequestUploadUrlUseCase, AsyncMock, AsyncMock]:
    """Build a use case with AsyncMock ports."""
    repo = AsyncMock()
    storage = AsyncMock()
    use_case = RequestUploadUrlUseCase(repo, storage, cdn_base_url="https://cdn.example.com")
    return use_case, repo, storage


async def test_request_upload_url_happy_path() -> None:
    """A valid image request produces a presigned URL and persists a PENDING asset."""
    use_case, repo, storage = _make_use_case()
    workspace_id = uuid4()
    user_id = uuid4()
    expires = datetime.now(UTC) + timedelta(minutes=10)
    storage.generate_presigned_upload_url.return_value = PresignedUpload(
        url="https://r2.example.com/signed",
        key="placeholder",
        expires_at=expires,
        headers={"Content-Type": "image/jpeg"},
    )

    output = await use_case.execute(
        RequestUploadUrlInput(
            workspace_id=workspace_id,
            uploaded_by=user_id,
            filename="cat.jpg",
            content_type="image/jpeg",
            size_bytes=1_500_000,
        )
    )

    repo.save.assert_awaited_once()
    saved = repo.save.await_args.args[0]
    assert saved.status == MediaStatus.PENDING
    assert saved.workspace_id == workspace_id
    assert saved.uploaded_by == user_id
    assert saved.mime_type == "image/jpeg"
    assert saved.file_size_bytes == 1_500_000
    assert saved.r2_key.startswith(f"workspaces/{workspace_id}/media/")
    assert saved.r2_key.endswith(".jpg")

    assert output.asset_id == saved.id
    assert output.upload_url == "https://r2.example.com/signed"
    assert output.cdn_url == f"https://cdn.example.com/{saved.r2_key}"
    storage.generate_presigned_upload_url.assert_awaited_once()
    kwargs = storage.generate_presigned_upload_url.await_args.kwargs
    assert kwargs["content_type"] == "image/jpeg"
    assert kwargs["size_bytes"] == 1_500_000


async def test_request_upload_url_rejects_unsupported_mime() -> None:
    """Unsupported MIME types raise :class:`UnsupportedMimeTypeError`."""
    use_case, repo, storage = _make_use_case()
    with pytest.raises(UnsupportedMimeTypeError):
        await use_case.execute(
            RequestUploadUrlInput(
                workspace_id=uuid4(),
                uploaded_by=uuid4(),
                filename="bad.exe",
                content_type="application/octet-stream",
                size_bytes=10,
            )
        )
    repo.save.assert_not_awaited()
    storage.generate_presigned_upload_url.assert_not_awaited()


async def test_request_upload_url_rejects_image_over_limit() -> None:
    """Images above 20MB are rejected."""
    use_case, repo, _ = _make_use_case()
    with pytest.raises(MediaTooLargeError):
        await use_case.execute(
            RequestUploadUrlInput(
                workspace_id=uuid4(),
                uploaded_by=uuid4(),
                filename="big.jpg",
                content_type="image/jpeg",
                size_bytes=MAX_IMAGE_BYTES + 1,
            )
        )
    repo.save.assert_not_awaited()


async def test_request_upload_url_accepts_video_under_limit() -> None:
    """Videos up to 500MB are allowed."""
    use_case, repo, storage = _make_use_case()
    storage.generate_presigned_upload_url.return_value = PresignedUpload(
        url="https://r2.example.com/signed",
        key="placeholder",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        headers={"Content-Type": "video/mp4"},
    )
    output = await use_case.execute(
        RequestUploadUrlInput(
            workspace_id=uuid4(),
            uploaded_by=uuid4(),
            filename="reel.mp4",
            content_type="video/mp4",
            size_bytes=MAX_VIDEO_BYTES,
        )
    )
    assert output.upload_url == "https://r2.example.com/signed"
    repo.save.assert_awaited_once()


async def test_request_upload_url_rejects_zero_size() -> None:
    """Zero or negative size is rejected as too-large (boundary)."""
    use_case, repo, _ = _make_use_case()
    with pytest.raises(MediaTooLargeError):
        await use_case.execute(
            RequestUploadUrlInput(
                workspace_id=uuid4(),
                uploaded_by=uuid4(),
                filename="empty.png",
                content_type="image/png",
                size_bytes=0,
            )
        )
    repo.save.assert_not_awaited()
