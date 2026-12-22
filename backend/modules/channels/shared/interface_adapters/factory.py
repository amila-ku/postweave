"""Gateway dispatchers keyed by ``(provider, platform)`` — Layer 3 (ADR-016).

Every gateway is registered under the provider that holds the platform
tokens (``direct`` = our own platform app, ``postforme`` = Post for Me) and
the platform it serves. Two resolution modes:

* **New connections** (connect / sync) — the provider comes from
  ``settings.channel_provider_routing`` for the platform.
* **Existing channels** (publish, disconnect, refresh) — the provider comes
  from the channel row (``Channel.provider``), so a channel keeps working on
  the provider it was connected through even after routing changes.

Adding a direct integration later = implement the ``("direct", platform)``
gateway and flip that platform's routing to ``direct``; nothing in the
scheduler, use cases or ports changes. Adding another unified provider =
one gateway class + registry entries + its webhook translator.

Gateway modules are imported lazily so a broken gateway cannot take the
whole module down at import time.
"""

from __future__ import annotations

import importlib
from typing import Any, cast

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings

from ..entities.channel import SUPPORTED_PLATFORMS, Channel, ChannelProvider, Platform
from ..entities.exceptions import UnsupportedPlatformError
from ..use_cases.ports import ChannelOAuthPort, ChannelPublisherPort, ProviderAccountsPort

_TWITTER = "modules.channels.twitter.interface_adapters.twitter_gateway:TwitterGateway"
_INSTAGRAM = "modules.channels.instagram.interface_adapters.instagram_gateway:InstagramGateway"
_FACEBOOK = "modules.channels.facebook.interface_adapters.facebook_gateway:FacebookGateway"
_TIKTOK = "modules.channels.tiktok.interface_adapters.tiktok_gateway:TikTokGateway"
_POSTFORME = "modules.channels.postforme.interface_adapters.postforme_gateway:PostForMeGateway"

# (provider, platform) -> ("module:Class", constructor kwargs). Each gateway
# implements both the OAuth and the publisher port.
_GATEWAYS: dict[tuple[ChannelProvider, Platform], tuple[str, dict[str, Any]]] = {
    ("direct", "twitter"): (_TWITTER, {}),
    ("direct", "instagram"): (_INSTAGRAM, {}),  # placeholder until built
    ("direct", "facebook"): (_FACEBOOK, {}),  # placeholder until built
    ("direct", "tiktok"): (_TIKTOK, {}),  # placeholder until built
    # Post for Me serves every platform; X stays routed to direct by default.
    **{("postforme", p): (_POSTFORME, {"platform": p}) for p in SUPPORTED_PLATFORMS},
}


def _load_class(path: str) -> type:
    """Import ``module:Class`` lazily."""
    module_name, _, class_name = path.partition(":")
    module = importlib.import_module(module_name)
    return cast(type, getattr(module, class_name))


def routed_provider(platform: Platform) -> ChannelProvider:
    """Return the provider NEW connections for ``platform`` should use."""
    return settings.channel_provider_routing.get(platform, "direct")


def _build(platform: Platform, provider: ChannelProvider | None, **infra: Any) -> Any:
    """Instantiate the gateway registered for ``(provider, platform)``."""
    resolved = provider or routed_provider(platform)
    entry = _GATEWAYS.get((resolved, platform))
    if entry is None:
        raise UnsupportedPlatformError(
            f"No gateway for platform={platform!r} via provider={resolved!r}"
        )
    path, kwargs = entry
    return _load_class(path)(**kwargs, **infra)


class OAuthDispatcher:
    """Resolve the correct :class:`ChannelOAuthPort` for a platform/provider."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        """Wire an optional shared httpx client (used by the gateways)."""
        self._http_client = http_client

    def for_platform(
        self, platform: Platform, provider: ChannelProvider | None = None
    ) -> ChannelOAuthPort:
        """Return the OAuth gateway; ``provider=None`` uses the routing setting."""
        return cast(ChannelOAuthPort, _build(platform, provider, http_client=self._http_client))

    def for_channel(self, channel: Channel) -> ChannelOAuthPort:
        """Return the OAuth gateway for an existing channel's stored provider."""
        return self.for_platform(channel.platform, channel.provider)

    def provider_accounts_for(
        self, platform: Platform, provider: ChannelProvider | None = None
    ) -> ProviderAccountsPort:
        """Return the provider-accounts port used by the sync flow.

        Raises:
            UnsupportedPlatformError: When the resolved gateway is a direct
                one — direct channels connect via the OAuth callback instead.
        """
        gateway = _build(platform, provider, http_client=self._http_client)
        if not isinstance(gateway, ProviderAccountsPort):
            raise UnsupportedPlatformError(
                f"{platform!r} is routed to a direct integration; "
                "it connects through the OAuth callback, not provider sync"
            )
        return gateway


class PublisherDispatcher:
    """Resolve the correct :class:`ChannelPublisherPort` for a platform/provider.

    Publisher gateways need the database session because they load the
    :class:`Channel`, post and media while executing ``publish_post_channel``.
    """

    def __init__(
        self,
        session: AsyncSession,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Wire the session + optional shared httpx client."""
        self._session = session
        self._http_client = http_client

    def for_platform(
        self, platform: Platform, provider: ChannelProvider | None = None
    ) -> ChannelPublisherPort:
        """Return the publisher gateway; ``provider=None`` uses the routing setting."""
        return cast(
            ChannelPublisherPort,
            _build(platform, provider, session=self._session, http_client=self._http_client),
        )
