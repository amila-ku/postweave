"""Unit tests for :class:`ConfirmUploadUseCase`."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.media.entities.exceptions import (
    MediaNotFoundError,
    MediaUploadIncompleteError,
)
from modules.media.entities.media_asset import MediaAsset, MediaStatus
from modules.media.use_cases.confirm_upload import (
    ConfirmUploadInput,
    ConfirmUploadUseCase,
)
from modules.media.use_cases.ports import ObjectHead


def _pending(size_bytes: int = 1000) -> MediaAsset:
    """Build a PENDING media asset for confirm flow tests."""
    return MediaAsset(
        id=uuid4(),
        workspace_id=uuid4(),
        uploaded_by=uuid4(),
        r2_key="workspaces/abc/media/x.jpg",
        cdn_url="https://cdn.example.com/workspaces/abc/media/x.jpg",
        mime_type="image/jpeg",
        file_size_bytes=size_bytes,
        status=MediaStatus.PENDING,
    )


def _make_use_case() -> tuple[ConfirmUploadUseCase, AsyncMock, AsyncMock]:
    """Build a use case with AsyncMock ports."""
    repo = AsyncMock()
    storage = AsyncMock()
    return ConfirmUploadUseCase(repo, storage), repo, storage


async def test_confirm_upload_marks_ready_when_object_exists() -> None:
    """A successful HEAD transitions the asset PENDING -> READY."""
    use_case, repo, storage = _make_use_case()
    asset = _pending(size_bytes=1000)
    repo.get_by_id.return_value = asset
    storage.head_object.return_value = ObjectHead(
        exists=True, size_bytes=2000, content_type="image/jpeg"
    )

    output = await use_case.execute(
        ConfirmUploadInput(
            asset_id=asset.id,
            width_px=800,
            height_px=600,
            duration_seconds=None,
        )
    )

    repo.save.assert_awaited_once()
    saved = repo.save.await_args.args[0]
    assert saved.status == MediaStatus.READY
    assert saved.file_size_bytes == 2000  # storage size beats client-declared
    assert saved.width_px == 800
    assert saved.height_px == 600

    assert output.status == MediaStatus.READY
    assert output.asset_id == asset.id


async def test_confirm_upload_not_found_raises() -> None:
    """A missing asset raises :class:`MediaNotFoundError`."""
    use_case, repo, storage = _make_use_case()
    repo.get_by_id.return_value = None
    with pytest.raises(MediaNotFoundError):
        await use_case.execute(ConfirmUploadInput(asset_id=uuid4()))
    storage.head_object.assert_not_awaited()
    repo.save.assert_not_awaited()


async def test_confirm_upload_missing_object_marks_failed() -> None:
    """If R2 says the object is missing, the asset transitions to FAILED."""
    use_case, repo, storage = _make_use_case()
    asset = _pending()
    repo.get_by_id.return_value = asset
    storage.head_object.return_value = ObjectHead(exists=False, size_bytes=None, content_type=None)

    with pytest.raises(MediaUploadIncompleteError):
        await use_case.execute(ConfirmUploadInput(asset_id=asset.id))

    repo.save.assert_awaited_once()
    saved = repo.save.await_args.args[0]
    assert saved.status == MediaStatus.FAILED
