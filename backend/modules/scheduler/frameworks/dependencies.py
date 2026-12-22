"""FastAPI / ARQ dependency wiring for the scheduler module — Layer 4."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session
from modules.posts.frameworks.dependencies import (
    get_post_channel_repository,
    get_post_repository,
)
from modules.posts.use_cases.ports import PostChannelRepository, PostRepository

from ..interface_adapters.factory import ChannelPublisherFactory
from ..interface_adapters.platform_lookup import SQLAlchemyChannelPlatformLookup
from ..use_cases.poll_due_posts import PollDuePostsUseCase
from ..use_cases.ports import (
    ChannelPlatformLookupPort,
    ChannelPublisherFactoryPort,
)
from ..use_cases.publish_post_channel import PublishPostChannelUseCase


def get_publisher_factory(
    session: AsyncSession = Depends(get_db_session),
) -> ChannelPublisherFactoryPort:
    """Return a session-bound :class:`ChannelPublisherFactory` (request-scoped)."""
    return ChannelPublisherFactory(session=session)


def get_channel_platform_lookup(
    session: AsyncSession = Depends(get_db_session),
) -> ChannelPlatformLookupPort:
    """Return the SQLAlchemy-backed channel platform lookup."""
    return SQLAlchemyChannelPlatformLookup(session)


def get_publish_post_channel_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
    pc_repo: PostChannelRepository = Depends(get_post_channel_repository),
    factory: ChannelPublisherFactoryPort = Depends(get_publisher_factory),
    lookup: ChannelPlatformLookupPort = Depends(get_channel_platform_lookup),
) -> PublishPostChannelUseCase:
    """Return a configured :class:`PublishPostChannelUseCase`."""
    return PublishPostChannelUseCase(post_repo, pc_repo, factory, lookup)


def get_poll_due_posts_use_case(
    post_repo: PostRepository = Depends(get_post_repository),
    pc_repo: PostChannelRepository = Depends(get_post_channel_repository),
) -> PollDuePostsUseCase:
    """Return a configured :class:`PollDuePostsUseCase`."""
    return PollDuePostsUseCase(post_repo, pc_repo)
