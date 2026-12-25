"""Presenters — Layer 3.

Translate use-case output DTOs into HTTP response schemas (Pydantic models).
Routers (Layer 4) call these to render the final JSON body inside the shared
``{data, meta}`` envelope.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..entities.post import PostStatus
from ..entities.post_channel import PostChannelStatus
from ..use_cases.create_post import CreatePostOutput
from ..use_cases.delete_post import DeletePostOutput
from ..use_cases.get_post import GetPostOutput
from ..use_cases.list_calendar import ListCalendarOutput
from ..use_cases.list_queue import ListQueueOutput
from ..use_cases.schedule_post import SchedulePostOutput
from ..use_cases.unschedule_post import UnschedulePostOutput
from ..use_cases.update_post import UpdatePostOutput

# ---- Request schemas --------------------------------------------------------


class CreatePostRequest(BaseModel):
    """Body for ``POST /posts``."""

    content: dict = Field(..., description="Per-platform content variants")
    target_channel_ids: list[UUID] = Field(default_factory=list)


class UpdatePostRequest(BaseModel):
    """Body for ``PATCH /posts/{id}``. All fields optional."""

    content: dict | None = None
    target_channel_ids: list[UUID] | None = None


class TikTokOptionsRequest(BaseModel):
    """Optional TikTok publish settings (ADR-013)."""

    disclosure_type: str | None = None
    allow_comment: bool = True
    allow_duet: bool = False
    allow_stitch: bool = False


class SchedulePostRequest(BaseModel):
    """Body for ``POST /posts/{id}/schedule``.

    Per ADR-008, ``scheduled_at_utc`` MUST be a timezone-aware ISO 8601
    string (the API receives it as a UTC datetime); ``user_timezone`` is the
    IANA tz string captured at scheduling time.
    """

    scheduled_at_utc: datetime
    user_timezone: str = Field(min_length=1, max_length=64)
    target_channel_ids: list[UUID] = Field(default_factory=list)
    tiktok_options: TikTokOptionsRequest | None = None
    tiktok_channel_ids: list[UUID] = Field(default_factory=list)


# ---- Response schemas --------------------------------------------------------


class PostChannelResponse(BaseModel):
    """Per-channel fan-out projection."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel_id: UUID
    status: PostChannelStatus
    platform_post_id: str | None = None
    platform_url: str | None = None
    attempt_count: int = 0
    last_error: str | None = None
    next_retry_at: datetime | None = None
    scheduled_at_utc: datetime | None = None
    published_at: datetime | None = None


class PostResponse(BaseModel):
    """HTTP response body for a single post."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    created_by: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]
    scheduled_at_utc: datetime | None = None
    user_timezone: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    channels: list[PostChannelResponse] = Field(default_factory=list)


class CreatePostResponse(BaseModel):
    """HTTP response body for ``POST /posts``."""

    id: UUID
    workspace_id: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]
    created_at: datetime


class SchedulePostResponse(BaseModel):
    """HTTP response body for ``POST /posts/{id}/schedule``."""

    id: UUID
    status: PostStatus
    scheduled_at_utc: datetime
    user_timezone: str
    post_channel_ids: list[UUID]


class UnschedulePostResponse(BaseModel):
    """HTTP response body for ``POST /posts/{id}/unschedule``."""

    id: UUID
    status: PostStatus


class UpdatePostResponse(BaseModel):
    """HTTP response body for ``PATCH /posts/{id}``."""

    id: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]


class DeletePostResponse(BaseModel):
    """HTTP response body for ``DELETE /posts/{id}``."""

    id: UUID
    deleted: bool


class CalendarItemResponse(BaseModel):
    """A single calendar grid item."""

    post_id: UUID
    status: PostStatus
    scheduled_at_utc: datetime | None = None
    user_timezone: str | None = None
    content: dict
    target_channel_ids: list[UUID] = Field(default_factory=list)


class CalendarListResponse(BaseModel):
    """HTTP response body for ``GET /posts/calendar``."""

    items: list[CalendarItemResponse]


class QueueItemResponse(BaseModel):
    """An upcoming-queue list item."""

    post_id: UUID
    status: PostStatus
    scheduled_at_utc: datetime
    user_timezone: str | None = None
    content: dict
    target_channel_ids: list[UUID] = Field(default_factory=list)


class QueueListResponse(BaseModel):
    """HTTP response body for ``GET /posts/queue``."""

    items: list[QueueItemResponse]


# ---- Presenter -------------------------------------------------------------


class PostPresenter:
    """Static helpers mapping output DTOs to response models."""

    @staticmethod
    def created(output: CreatePostOutput) -> CreatePostResponse:
        """Translate :class:`CreatePostOutput` to :class:`CreatePostResponse`."""
        return CreatePostResponse(
            id=output.post_id,
            workspace_id=output.workspace_id,
            status=output.status,
            content=output.content,
            target_channel_ids=output.target_channel_ids,
            created_at=output.created_at,
        )

    @staticmethod
    def updated(output: UpdatePostOutput) -> UpdatePostResponse:
        """Translate :class:`UpdatePostOutput` to :class:`UpdatePostResponse`."""
        return UpdatePostResponse(
            id=output.post_id,
            status=output.status,
            content=output.content,
            target_channel_ids=output.target_channel_ids,
        )

    @staticmethod
    def scheduled(output: SchedulePostOutput) -> SchedulePostResponse:
        """Translate :class:`SchedulePostOutput` to :class:`SchedulePostResponse`."""
        return SchedulePostResponse(
            id=output.post_id,
            status=output.status,
            scheduled_at_utc=output.scheduled_at_utc,
            user_timezone=output.user_timezone,
            post_channel_ids=output.post_channel_ids,
        )

    @staticmethod
    def unscheduled(output: UnschedulePostOutput) -> UnschedulePostResponse:
        """Translate :class:`UnschedulePostOutput` to :class:`UnschedulePostResponse`."""
        return UnschedulePostResponse(id=output.post_id, status=output.status)

    @staticmethod
    def deleted(output: DeletePostOutput) -> DeletePostResponse:
        """Translate :class:`DeletePostOutput` to :class:`DeletePostResponse`."""
        return DeletePostResponse(id=output.post_id, deleted=output.deleted)

    @staticmethod
    def single(output: GetPostOutput) -> PostResponse:
        """Translate :class:`GetPostOutput` to :class:`PostResponse`."""
        return PostResponse(
            id=output.post_id,
            workspace_id=output.workspace_id,
            created_by=output.created_by,
            status=output.status,
            content=output.content,
            target_channel_ids=output.target_channel_ids,
            scheduled_at_utc=output.scheduled_at_utc,
            user_timezone=output.user_timezone,
            created_at=output.created_at,
            updated_at=output.updated_at,
            channels=[
                PostChannelResponse(
                    id=c.id,
                    channel_id=c.channel_id,
                    status=c.status,
                    platform_post_id=c.platform_post_id,
                    platform_url=c.platform_url,
                    attempt_count=c.attempt_count,
                    last_error=c.last_error,
                    next_retry_at=c.next_retry_at,
                    scheduled_at_utc=c.scheduled_at_utc,
                    published_at=c.published_at,
                )
                for c in output.channels
            ],
        )

    @staticmethod
    def calendar(output: ListCalendarOutput) -> CalendarListResponse:
        """Translate :class:`ListCalendarOutput` to :class:`CalendarListResponse`."""
        return CalendarListResponse(
            items=[
                CalendarItemResponse(
                    post_id=i.post_id,
                    status=i.status,
                    scheduled_at_utc=i.scheduled_at_utc,
                    user_timezone=i.user_timezone,
                    content=i.content,
                    target_channel_ids=i.target_channel_ids,
                )
                for i in output.items
            ]
        )

    @staticmethod
    def queue(output: ListQueueOutput) -> QueueListResponse:
        """Translate :class:`ListQueueOutput` to :class:`QueueListResponse`."""
        return QueueListResponse(
            items=[
                QueueItemResponse(
                    post_id=i.post_id,
                    status=i.status,
                    scheduled_at_utc=i.scheduled_at_utc,
                    user_timezone=i.user_timezone,
                    content=i.content,
                    target_channel_ids=i.target_channel_ids,
                )
                for i in output.items
            ]
        )
