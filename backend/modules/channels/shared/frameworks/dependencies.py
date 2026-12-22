"""FastAPI dependency-injection wiring for the channels module — Layer 4.

These thin factories instantiate concrete adapters and the use cases that
depend on them. Use cases (Layer 2) depend on the abstract port — the
adapter is selected here at the outermost layer.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable

import httpx
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session
from modules.posts.frameworks.dependencies import (
    get_post_channel_repository,
    get_post_repository,
)
from modules.posts.use_cases.ports import PostChannelRepository, PostRepository

from ..entities.channel import ChannelProvider, Platform
from ..interface_adapters.factory import (
    OAuthDispatcher,
    PublisherDispatcher,
    routed_provider,
)
from ..interface_adapters.repositories import (
    SQLAlchemyChannelRepository,
    SQLAlchemyOAuthStateRepository,
)
from ..use_cases.complete_oauth import CompleteOAuthUseCase
from ..use_cases.disconnect_channel import DisconnectChannelUseCase
from ..use_cases.init_oauth import InitOAuthUseCase
from ..use_cases.list_channels import ListChannelsUseCase
from ..use_cases.ports import (
    ChannelRepository,
    OAuthStateRepository,
)
from ..use_cases.reconcile_provider_event import ReconcileProviderEventUseCase
from ..use_cases.refresh_channel_token import RefreshChannelTokenUseCase
from ..use_cases.sync_provider_channels import SyncProviderChannelsUseCase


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


def get_init_oauth_use_case_factory(
    state_repo: OAuthStateRepository = Depends(get_oauth_state_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`InitOAuthUseCase` for a platform."""

    def _build(platform: Platform) -> InitOAuthUseCase:
        # New connections use the platform's routed provider (ADR-016).
        return InitOAuthUseCase(
            state_repo=state_repo,
            oauth_port=dispatcher.for_platform(platform),
        )

    return _build


def get_complete_oauth_use_case_factory(
    state_repo: OAuthStateRepository = Depends(get_oauth_state_repository),
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`CompleteOAuthUseCase` for a platform."""

    def _build(platform: Platform) -> CompleteOAuthUseCase:
        # The code-exchange callback only exists for direct integrations
        # (provider flows complete via sync), so pin the direct gateway.
        return CompleteOAuthUseCase(
            state_repo=state_repo,
            channel_repo=channel_repo,
            oauth_port=dispatcher.for_platform(platform, "direct"),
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

    def _build(platform: Platform, provider: ChannelProvider) -> DisconnectChannelUseCase:
        # Called with the channel's stored route so revocation goes to
        # whoever actually holds the tokens.
        return DisconnectChannelUseCase(
            channel_repo=channel_repo,
            oauth_port=dispatcher.for_platform(platform, provider),
        )

    return _build


def get_refresh_channel_token_use_case_factory(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
):
    """Return a callable that builds :class:`RefreshChannelTokenUseCase` for a platform."""

    def _build(platform: Platform, provider: ChannelProvider) -> RefreshChannelTokenUseCase:
        return RefreshChannelTokenUseCase(
            channel_repo=channel_repo,
            oauth_port=dispatcher.for_platform(platform, provider),
        )

    return _build


def get_sync_provider_channels_use_case_factory(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    dispatcher: OAuthDispatcher = Depends(get_oauth_dispatcher),
) -> Callable[[Platform], SyncProviderChannelsUseCase]:
    """Return a callable that builds :class:`SyncProviderChannelsUseCase`.

    Uses the platform's routed provider; raises ``UnsupportedPlatformError``
    when the platform is routed to a direct integration (ADR-016).
    """

    def _build(platform: Platform) -> SyncProviderChannelsUseCase:
        return SyncProviderChannelsUseCase(
            channel_repo,
            dispatcher.provider_accounts_for(platform),
            provider=routed_provider(platform),
        )

    return _build


def get_reconcile_provider_event_use_case(
    channel_repo: ChannelRepository = Depends(get_channel_repository),
    post_repo: PostRepository = Depends(get_post_repository),
    post_channel_repo: PostChannelRepository = Depends(get_post_channel_repository),
) -> ReconcileProviderEventUseCase:
    """Build the provider-neutral webhook reconciler (ADR-016)."""
    return ReconcileProviderEventUseCase(
        channel_repo=channel_repo,
        post_channel_repo=post_channel_repo,
        post_repo=post_repo,
    )
