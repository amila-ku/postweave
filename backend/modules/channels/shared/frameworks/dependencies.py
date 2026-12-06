"""FastAPI dependency-injection wiring for the channels module — Layer 4.

These thin factories instantiate concrete adapters and the use cases that
depend on them. Use cases (Layer 2) depend on the abstract port — the
adapter is selected here at the outermost layer.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session

from ..entities.channel import Platform
from ..interface_adapters.factory import OAuthDispatcher, PublisherDispatcher
from ..interface_adapters.repositories import (
    SQLAlchemyChannelRepository,
    SQLAlchemyOAuthStateRepository,
)
from ..use_cases.complete_oauth import CompleteOAuthUseCase
from ..use_cases.disconnect_channel import DisconnectChannelUseCase
from ..use_cases.init_oauth import InitOAuthUseCase
from ..use_cases.list_channels import ListChannelsUseCase
from ..use_cases.ports import (
    ChannelOAuthPort,
    ChannelRepository,
    OAuthStateRepository,
)
from ..use_cases.refresh_channel_token import RefreshChannelTokenUseCase


async def get_http_client() -> AsyncIterator[httpx.AsyncClient]:
    """Yield a request-scoped httpx client (30s timeout per §8 contract)."""
    async with httpx.AsyncClient(timeout=30) as client:
        yield client


def get_channel_repository(
    session: AsyncSession = Depends(get_db_session),
) -> ChannelRepository:
    """Return a SQLAlchemy-backed :class:`ChannelRepository`."""
    return SQLAlchemyChannelRepository(session)


def get_oauth_state_repository(
    session: AsyncSession = Depends(get_db_session),
) -> OAuthStateRepository:
    """Return a SQLAlchemy-backed :class:`OAuthStateRepository`."""
    return SQLAlchemyOAuthStateRepository(session)


def get_oauth_dispatcher(
    http_client: httpx.AsyncClient = Depends(get_http_client),
) -> OAuthDispatcher:
    """Return the per-request :class:`OAuthDispatcher`."""
    return OAuthDispatcher(http_client=http_client)


def get_publisher_dispatcher(
    session: AsyncSession = Depends(get_db_session),
    http_client: httpx.AsyncClient = Depends(get_http_client),
) -> PublisherDispatcher:
    """Return the per-request :class:`PublisherDispatcher`."""
    return PublisherDispatcher(session=session, http_client=http_client)


# ---- Use case factories ----------------------------------------------------


def _resolve_oauth_port(platform: Platform, dispatcher: OAuthDispatcher) -> ChannelOAuthPort:
    """Pick the right :class:`ChannelOAuthPort` for the given platform."""
    return dispatcher.for_platform(platform)


def get_init_oauth_use_case_factory(
    state_repo: OAuthStateRepository = Depends(get_oauth_state_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`InitOAuthUseCase` for a platform."""

    def _build(platform: Platform) -> InitOAuthUseCase:
        return InitOAuthUseCase(
            state_repo=state_repo,
            oauth_port=_resolve_oauth_port(platform, dispatcher),
        )

    return _build


def get_complete_oauth_use_case_factory(
    state_repo: OAuthStateRepository = Depends(get_oauth_state_repository),
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`CompleteOAuthUseCase` for a platform."""

    def _build(platform: Platform) -> CompleteOAuthUseCase:
        return CompleteOAuthUseCase(
            state_repo=state_repo,
            channel_repo=channel_repo,
            oauth_port=_resolve_oauth_port(platform, dispatcher),
        )

    return _build


def get_list_channels_use_case(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
) -> ListChannelsUseCase:
    """FastAPI factory for :class:`ListChannelsUseCase`."""
    return ListChannelsUseCase(channel_repo=channel_repo)


def get_disconnect_channel_use_case_factory(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`DisconnectChannelUseCase` for a platform."""

    def _build(platform: Platform) -> DisconnectChannelUseCase:
        return DisconnectChannelUseCase(
            channel_repo=channel_repo,
            oauth_port=_resolve_oauth_port(platform, dispatcher),
        )

    return _build


def get_refresh_channel_token_use_case_factory(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`RefreshChannelTokenUseCase` for a platform."""

    def _build(platform: Platform) -> RefreshChannelTokenUseCase:
        return RefreshChannelTokenUseCase(
            channel_repo=channel_repo,
            oauth_port=_resolve_oauth_port(platform, dispatcher),
        )

    return _build
