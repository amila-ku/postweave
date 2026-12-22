"""FastAPI router for the posts module — Layer 4.

Thin glue. Each handler validates input, calls a controller, and returns the
presenter's response wrapped in the shared ``{data, meta}`` envelope.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from core.exceptions import AuthorizationError
from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

from ..interface_adapters.controllers import (
    CreatePostController,
    DeletePostController,
    GetPostController,
    ListCalendarController,
    ListQueueController,
    SchedulePostController,
    UnschedulePostController,
    UpdatePostController,
)
from ..interface_adapters.presenters import (
    CreatePostRequest,
    PostPresenter,
    SchedulePostRequest,
    UpdatePostRequest,
)
from ..use_cases.create_post import CreatePostUseCase
from ..use_cases.delete_post import DeletePostUseCase
from ..use_cases.get_post import GetPostUseCase
from ..use_cases.list_calendar import ListCalendarUseCase
from ..use_cases.list_queue import ListQueueUseCase
from ..use_cases.schedule_post import SchedulePostUseCase, TikTokOptions
from ..use_cases.unschedule_post import UnschedulePostUseCase
from ..use_cases.update_post import UpdatePostUseCase
from .dependencies import (
    get_create_post_use_case,
    get_delete_post_use_case,
    get_get_post_use_case,
    get_list_calendar_use_case,
    get_list_queue_use_case,
    get_schedule_post_use_case,
    get_unschedule_post_use_case,
    get_update_post_use_case,
)

router = APIRouter(prefix="/posts", tags=["posts"])


def _require_workspace(current_user: CurrentUser) -> UUID:
    """Return the caller's active workspace id, raising 403 if absent."""
    if current_user.workspace_id is None:
        raise AuthorizationError(
            "Active workspace is required (log in again, or refresh with workspace_id)"
        )
    return current_user.workspace_id


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_post(
    body: CreatePostRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[CreatePostUseCase, Depends(get_create_post_use_case)],
) -> dict:
    """Create a new DRAFT post in the active workspace."""
    workspace_id = _require_workspace(current_user)
    controller = CreatePostController(use_case)
    output = await controller.handle(
        workspace_id=workspace_id,
        created_by=current_user.user_id,
        content=body.content,
        target_channel_ids=body.target_channel_ids,
    )
    return envelope(PostPresenter.created(output).model_dump(mode="json"))


@router.patch("/{post_id}", status_code=status.HTTP_200_OK)
async def update_post(
    post_id: UUID,
    body: UpdatePostRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[UpdatePostUseCase, Depends(get_update_post_use_case)],
) -> dict:
    """Update a DRAFT post's content and/or target channel set."""
    _require_workspace(current_user)
    controller = UpdatePostController(use_case)
    output = await controller.handle(
        post_id=post_id,
        content=body.content,
        target_channel_ids=body.target_channel_ids,
    )
    return envelope(PostPresenter.updated(output).model_dump(mode="json"))


@router.post("/{post_id}/schedule", status_code=status.HTTP_200_OK)
async def schedule_post(
    post_id: UUID,
    body: SchedulePostRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[SchedulePostUseCase, Depends(get_schedule_post_use_case)],
) -> dict:
    """Schedule a draft post for publish at a future UTC time (ADR-008)."""
    _require_workspace(current_user)
    tt = body.tiktok_options
    tt_opts = (
        TikTokOptions(
            disclosure_type=tt.disclosure_type,
            allow_comment=tt.allow_comment,
            allow_duet=tt.allow_duet,
            allow_stitch=tt.allow_stitch,
        )
        if tt is not None
        else None
    )
    controller = SchedulePostController(use_case)
    output = await controller.handle(
        post_id=post_id,
        scheduled_at_utc=body.scheduled_at_utc,
        user_timezone=body.user_timezone,
        target_channel_ids=body.target_channel_ids,
        tiktok_options=tt_opts,
        tiktok_channel_ids=body.tiktok_channel_ids,
    )
    return envelope(PostPresenter.scheduled(output).model_dump(mode="json"))


@router.post("/{post_id}/unschedule", status_code=status.HTTP_200_OK)
async def unschedule_post(
    post_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[UnschedulePostUseCase, Depends(get_unschedule_post_use_case)],
) -> dict:
    """Cancel a scheduled post — returns it to DRAFT and removes fan-out rows."""
    _require_workspace(current_user)
    controller = UnschedulePostController(use_case)
    output = await controller.handle(post_id=post_id)
    return envelope(PostPresenter.unscheduled(output).model_dump(mode="json"))


@router.delete("/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_post(
    post_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[DeletePostUseCase, Depends(get_delete_post_use_case)],
) -> Response:
    """Soft-delete a post (ADR-009)."""
    _require_workspace(current_user)
    controller = DeletePostController(use_case)
    await controller.handle(post_id=post_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/calendar", status_code=status.HTTP_200_OK)
async def list_calendar(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[ListCalendarUseCase, Depends(get_list_calendar_use_case)],
    start: datetime = Query(..., description="UTC-aware lower bound (inclusive)"),
    end: datetime = Query(..., description="UTC-aware upper bound (exclusive)"),
) -> dict:
    """Return scheduled / published posts inside the ``[start, end)`` UTC window."""
    workspace_id = _require_workspace(current_user)
    controller = ListCalendarController(use_case)
    output = await controller.handle(workspace_id=workspace_id, start=start, end=end)
    return envelope(PostPresenter.calendar(output).model_dump(mode="json"))


@router.get("/queue", status_code=status.HTTP_200_OK)
async def list_queue(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[ListQueueUseCase, Depends(get_list_queue_use_case)],
    limit: int = Query(20, ge=1, le=100),
    after: datetime | None = Query(None, description="UTC-aware lower bound (exclusive)"),
) -> dict:
    """Return the next ``limit`` upcoming scheduled posts."""
    workspace_id = _require_workspace(current_user)
    controller = ListQueueController(use_case)
    output = await controller.handle(workspace_id=workspace_id, after=after, limit=limit)
    return envelope(PostPresenter.queue(output).model_dump(mode="json"))


@router.get("/{post_id}", status_code=status.HTTP_200_OK)
async def get_post(
    post_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[GetPostUseCase, Depends(get_get_post_use_case)],
) -> dict:
    """Return a single post with its channel fan-out rows."""
    _require_workspace(current_user)
    controller = GetPostController(use_case)
    output = await controller.handle(post_id=post_id)
    return envelope(PostPresenter.single(output).model_dump(mode="json"))
