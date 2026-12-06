"""FastAPI dependency wiring for the media module — Layer 4."""

from __future__ import annotations

from functools import lru_cache

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.db import get_db_session

from ..interface_adapters.r2_storage import R2ObjectStorage, build_r2_storage
from ..interface_adapters.repositories import SQLAlchemyMediaRepository
from ..use_cases.confirm_upload import ConfirmUploadUseCase
from ..use_cases.delete_media import DeleteMediaUseCase
from ..use_cases.list_media import ListMediaUseCase
from ..use_cases.ports import MediaRepository, ObjectStoragePort
from ..use_cases.request_upload_url import RequestUploadUrlUseCase


@lru_cache(maxsize=1)
def _get_r2() -> R2ObjectStorage:
    """Return a process-singleton :class:`R2ObjectStorage` instance."""
    return build_r2_storage()


def get_media_repository(
    session: AsyncSession = Depends(get_db_session),
) -> MediaRepository:
    """Return the SQLAlchemy-backed :class:`MediaRepository`."""
    return SQLAlchemyMediaRepository(session)


def get_object_storage() -> ObjectStoragePort:
    """Return the R2-backed :class:`ObjectStoragePort` singleton."""
    return _get_r2()


def get_request_upload_url_use_case(
    media_repo: MediaRepository = Depends(get_media_repository),
    storage: ObjectStoragePort = Depends(get_object_storage),
) -> RequestUploadUrlUseCase:
    """Return a configured :class:`RequestUploadUrlUseCase`."""
    settings = get_settings()
    return RequestUploadUrlUseCase(media_repo, storage, cdn_base_url=settings.r2_public_cdn_url)


def get_confirm_upload_use_case(
    media_repo: MediaRepository = Depends(get_media_repository),
    storage: ObjectStoragePort = Depends(get_object_storage),
) -> ConfirmUploadUseCase:
    """Return a configured :class:`ConfirmUploadUseCase`."""
    return ConfirmUploadUseCase(media_repo, storage)


def get_list_media_use_case(
    media_repo: MediaRepository = Depends(get_media_repository),
) -> ListMediaUseCase:
    """Return a configured :class:`ListMediaUseCase`."""
    return ListMediaUseCase(media_repo)


def get_delete_media_use_case(
    media_repo: MediaRepository = Depends(get_media_repository),
) -> DeleteMediaUseCase:
    """Return a configured :class:`DeleteMediaUseCase`."""
    return DeleteMediaUseCase(media_repo)
