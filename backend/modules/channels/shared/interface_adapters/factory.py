"""Per-platform OAuth + Publisher gateway dispatchers — Layer 3.

The dispatchers are simple maps ``platform -> concrete gateway`` used by
controllers and the worker to pick the right adapter for a given channel.

Gateway modules are imported lazily to keep startup cost low and to allow
the channels module to be importable even when an httpx-heavy gateway
dependency is broken in a non-current platform.
"""

from __future__ import annotations

import importlib

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..entities.channel import Platform
from ..entities.exceptions import UnsupportedPlatformError
from ..use_cases.ports import ChannelOAuthPort, ChannelPublisherPort

# Gateway class locations — kept as ``"module:Class"`` strings so we don't
# import every platform gateway at startup.
_OAUTH_GATEWAYS: dict[Platform, str] = {
    "twitter": "modules.channels.twitter.interface_adapters.twitter_gateway:TwitterGateway",
    "instagram": (
        "modules.channels.instagram.interface_adapters.instagram_gateway:InstagramGateway"
    ),
    "facebook": "modules.channels.facebook.interface_adapters.facebook_gateway:FacebookGateway",
    "tiktok": "modules.channels.tiktok.interface_adapters.tiktok_gateway:TikTokGateway",
}

# Publisher gateways currently share the same class with the OAuth gateway —
# each platform's gateway implements both ports. The map is kept separate so
# we can split them later without breaking callers.
_PUBLISHER_GATEWAYS: dict[Platform, str] = dict(_OAUTH_GATEWAYS)


def _load_class(path: str) -> type:
    """Import ``module:Class`` lazily."""
    module_name, _, class_name = path.partition(":")
    module = importlib.import_module(module_name)
    return getattr(module, class_name)


class OAuthDispatcher:
    """Resolve the correct :class:`ChannelOAuthPort` for a platform."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        """Wire an optional shared httpx client (used by the gateways)."""
        self._http_client = http_client

    def for_platform(self, platform: Platform) -> ChannelOAuthPort:
        """Instantiate the platform's OAuth gateway."""
        cls = _OAUTH_GATEWAYS.get(platform)
        if cls is None:
            raise UnsupportedPlatformError(f"Unsupported platform: {platform}")
        gateway_cls = _load_class(cls)
        return gateway_cls(http_client=self._http_client)  # type: ignore[no-any-return]


class PublisherDispatcher:
    """Resolve the correct :class:`ChannelPublisherPort` for a platform.

    Publisher gateways need access to the database session because they
    load the :class:`Channel` and post data while executing
    ``publish_post_channel``.
    """

    def __init__(
        self,
        session: AsyncSession,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Wire the session + optional shared httpx client."""
        self._session = session
        self._http_client = http_client

    def for_platform(self, platform: Platform) -> ChannelPublisherPort:
        """Instantiate the platform's publisher gateway."""
        cls = _PUBLISHER_GATEWAYS.get(platform)
        if cls is None:
            raise UnsupportedPlatformError(f"Unsupported platform: {platform}")
        gateway_cls = _load_class(cls)
        return gateway_cls(  # type: ignore[no-any-return]
            session=self._session,
            http_client=self._http_client,
        )
