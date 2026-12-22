"""FastAPI router for the media module — Layer 4.

Thin glue. Each handler validates input, calls a controller, and returns the
presenter's response wrapped in the shared ``{data, meta}`` envelope.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from core.exceptions import AuthorizationError
from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

from ..interface_adapters.controllers import (
    ConfirmUploadController,
    DeleteMediaController,
    ListMediaController,
    RequestUploadUrlController,
)
from ..interface_adapters.presenters import (
    ConfirmUploadRequest,
    MediaPresenter,
    RequestUploadUrlRequest,
)
from ..use_cases.confirm_upload import ConfirmUploadUseCase
from ..use_cases.delete_media import DeleteMediaUseCase
from ..use_cases.list_media import ListMediaUseCase
from ..use_cases.request_upload_url import RequestUploadUrlUseCase
from .dependencies import (
    get_confirm_upload_use_case,
    get_delete_media_use_case,
    get_list_media_use_case,
    get_request_upload_url_use_case,
)

router = APIRouter(prefix="/media", tags=["media"])


def _require_workspace(current_user: CurrentUser) -> UUID:
    """Return the caller's active workspace id, raising 403 if absent."""
    if current_user.workspace_id is None:
        raise AuthorizationError(
            "Active workspace is required (log in again, or refresh with workspace_id)"
        )
    return current_user.workspace_id


@router.post("/upload-url", status_code=status.HTTP_201_CREATED)
async def request_upload_url(
    body: RequestUploadUrlRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[RequestUploadUrlUseCase, Depends(get_request_upload_url_use_case)],
) -> dict:
    """Return a presigned R2 PUT URL the client uses to upload directly."""
    workspace_id = _require_workspace(current_user)
    controller = RequestUploadUrlController(use_case)
    output = await controller.handle(
        workspace_id=workspace_id,
        uploaded_by=current_user.user_id,
        filename=body.filename,
        content_type=body.content_type,
        size_bytes=body.size_bytes,
    )
    return envelope(MediaPresenter.upload_url(output).model_dump(mode="json"))


@router.post("/{asset_id}/confirm", status_code=status.HTTP_200_OK)
async def confirm_upload(
    asset_id: UUID,
    body: ConfirmUploadRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[ConfirmUploadUseCase, Depends(get_confirm_upload_use_case)],
) -> dict:
    """Confirm a direct-to-R2 upload; transitions the asset to READY."""
    _require_workspace(current_user)
    controller = ConfirmUploadController(use_case)
    output = await controller.handle(
        asset_id=asset_id,
        width_px=body.width_px,
        height_px=body.height_px,
        duration_seconds=body.duration_seconds,
    )
    return envelope(MediaPresenter.confirmed(output).model_dump(mode="json"))


@router.get("", status_code=status.HTTP_200_OK)
async def list_media(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[ListMediaUseCase, Depends(get_list_media_use_case)],
    limit: int = Query(50, ge=1, le=200),
    cursor: UUID | None = Query(None),
) -> dict:
    """Return a page of non-deleted media assets for the workspace."""
    workspace_id = _require_workspace(current_user)
    controller = ListMediaController(use_case)
    output = await controller.handle(workspace_id=workspace_id, limit=limit, cursor=cursor)
    return envelope(MediaPresenter.listing(output).model_dump(mode="json"))


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media(
    asset_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[DeleteMediaUseCase, Depends(get_delete_media_use_case)],
) -> Response:
    """Soft-delete a media asset (ADR-009)."""
    _require_workspace(current_user)
    controller = DeleteMediaController(use_case)
    await controller.handle(asset_id=asset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
