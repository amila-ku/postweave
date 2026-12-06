"""FastAPI dependency wiring for the posts module — Layer 4."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session

from ..interface_adapters.repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostRepository,
)
from ..use_cases.create_post import CreatePostUseCase
from ..use_cases.delete_post import DeletePostUseCase
from ..use_cases.get_post import GetPostUseCase
from ..use_cases.list_calendar import ListCalendarUseCase
from ..use_cases.list_queue import ListQueueUseCase
from ..use_cases.mark_publishing import MarkPublishingUseCase
from ..use_cases.ports import PostChannelRepository, PostRepository
from ..use_cases.schedule_post import SchedulePostUseCase
from ..use_cases.unschedule_post import UnschedulePostUseCase
from ..use_cases.update_post import UpdatePostUseCase


def get_post_repository(
    session: AsyncSession = Depends(get_db_session),
) -> PostRepository:
    """Return the SQLAlchemy-backed :class:`PostRepository`."""
    return SQLAlchemyPostRepository(session)


def get_post_channel_repository(
    session: AsyncSession = Depends(get_db_session),
) -> PostChannelRepository:
    """Return the SQLAlchemy-backed :class:`PostChannelRepository`."""
    return SQLAlchemyPostChannelRepository(session)


def get_create_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> CreatePostUseCase:
    """Return a configured :class:`CreatePostUseCase`."""
    return CreatePostUseCase(post_repo)


def get_update_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> UpdatePostUseCase:
    """Return a configured :class:`UpdatePostUseCase`."""
    return UpdatePostUseCase(post_repo)


def get_schedule_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
    pc_repo: PostChannelRepository = Depends(get_post_channel_repository),
) -> SchedulePostUseCase:
    """Return a configured :class:`SchedulePostUseCase`."""
    return SchedulePostUseCase(post_repo, pc_repo)


def get_unschedule_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
    pc_repo: PostChannelRepository = Depends(get_post_channel_repository),
) -> UnschedulePostUseCase:
    """Return a configured :class:`UnschedulePostUseCase`."""
    return UnschedulePostUseCase(post_repo, pc_repo)


def get_delete_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> DeletePostUseCase:
    """Return a configured :class:`DeletePostUseCase`."""
    return DeletePostUseCase(post_repo)


def get_get_post_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
    pc_repo: PostChannelRepository = Depends(get_post_channel_repository),
) -> GetPostUseCase:
    """Return a configured :class:`GetPostUseCase`."""
    return GetPostUseCase(post_repo, pc_repo)


def get_list_calendar_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> ListCalendarUseCase:
    """Return a configured :class:`ListCalendarUseCase`."""
    return ListCalendarUseCase(post_repo)


def get_list_queue_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> ListQueueUseCase:
    """Return a configured :class:`ListQueueUseCase`."""
    return ListQueueUseCase(post_repo)


def get_mark_publishing_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
) -> MarkPublishingUseCase:
    """Return a configured :class:`MarkPublishingUseCase`."""
    return MarkPublishingUseCase(post_repo)
