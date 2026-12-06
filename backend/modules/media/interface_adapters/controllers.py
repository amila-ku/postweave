"""Controllers — Layer 3.

Translate HTTP request payloads into use-case input DTOs and call the use
case. Routers (Layer 4) call these and pass the result to a Presenter.
"""

from __future__ import annotations

from uuid import UUID

from ..use_cases.confirm_upload import (
    ConfirmUploadInput,
    ConfirmUploadOutput,
    ConfirmUploadUseCase,
)
from ..use_cases.delete_media import (
    DeleteMediaInput,
    DeleteMediaOutput,
    DeleteMediaUseCase,
)
from ..use_cases.list_media import (
    ListMediaInput,
    ListMediaOutput,
    ListMediaUseCase,
)
from ..use_cases.request_upload_url import (
    RequestUploadUrlInput,
    RequestUploadUrlOutput,
    RequestUploadUrlUseCase,
)


class RequestUploadUrlController:
    """Bridge ``POST /media/upload-url`` to :class:`RequestUploadUrlUseCase`."""

    def __init__(self, use_case: RequestUploadUrlUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        workspace_id: UUID,
        uploaded_by: UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
    ) -> RequestUploadUrlOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            RequestUploadUrlInput(
                workspace_id=workspace_id,
                uploaded_by=uploaded_by,
                filename=filename,
                content_type=content_type,
                size_bytes=size_bytes,
            )
        )


class ConfirmUploadController:
    """Bridge ``POST /media/{id}/confirm`` to :class:`ConfirmUploadUseCase`."""

    def __init__(self, use_case: ConfirmUploadUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        asset_id: UUID,
        width_px: int | None,
        height_px: int | None,
        duration_seconds: float | None,
    ) -> ConfirmUploadOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            ConfirmUploadInput(
                asset_id=asset_id,
                width_px=width_px,
                height_px=height_px,
                duration_seconds=duration_seconds,
            )
        )


class ListMediaController:
    """Bridge ``GET /media`` to :class:`ListMediaUseCase`."""

    def __init__(self, use_case: ListMediaUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self, *, workspace_id: UUID, limit: int, cursor: UUID | None
    ) -> ListMediaOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            ListMediaInput(workspace_id=workspace_id, limit=limit, cursor=cursor)
        )


class DeleteMediaController:
    """Bridge ``DELETE /media/{id}`` to :class:`DeleteMediaUseCase`."""

    def __init__(self, use_case: DeleteMediaUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, asset_id: UUID) -> DeleteMediaOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(DeleteMediaInput(asset_id=asset_id))
