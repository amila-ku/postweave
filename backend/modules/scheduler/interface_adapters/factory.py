"""Channel publisher factory — Layer 3.

Resolves a channel route ``(platform, provider)`` to the concrete
:class:`ChannelPublisherPort` by delegating to the channels module's
:class:`~modules.channels.shared.interface_adapters.factory.PublisherDispatcher`
(ADR-016). The dispatcher owns the ``(provider, platform) -> gateway``
registry, so adding a direct integration later is a channels-module change
only; the scheduler never names a gateway class.

Gateways need the worker's DB session (they load the post, channel and
media, and persist provider post ids) — the factory is therefore built per
session. Construction failures degrade to :class:`StubChannelPublisher`,
which raises so the use case records a terminal failure with the reason.
"""

from __future__ import annotations

from typing import cast
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.telemetry import get_logger

from ..use_cases.ports import (
    ChannelPublisherFactoryPort,
    ChannelPublisherPort,
    PublishResult,
)

logger = get_logger(__name__)


_SUPPORTED_PLATFORMS = ("instagram", "facebook", "tiktok", "twitter")


class StubChannelPublisher(ChannelPublisherPort):
    """Publisher used when no gateway can be resolved for a route.

    Raises so the scheduler records a terminal FAILED row (with the reason)
    rather than retrying forever.
    """

    def __init__(self, platform: str, *, reason: str | None = None) -> None:
        """Capture the platform and a human-readable reason for logging."""
        self._platform = platform
        self._reason = reason or (
            f"No publisher implementation available for platform={platform!r}"
        )

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Raise with the stored reason (the use case records it)."""
        logger.warning(
            "scheduler.publisher.stub_invoked",
            platform=self._platform,
            post_channel_id=str(post_channel_id),
            reason=self._reason,
        )
        raise NotImplementedError(self._reason)


class ChannelPublisherFactory(ChannelPublisherFactoryPort):
    """Route-to-publisher factory backed by the channels dispatcher.

    Args:
        session: DB session the gateways publish through (required for real
            publishing; ``None`` only makes sense with ``overrides``).
        http_client: Optional shared httpx client for the gateways.
        overrides: Pre-built publishers keyed by ``(platform, provider)``,
            for tests.
    """

    def __init__(
        self,
        *,
        session: AsyncSession | None = None,
        http_client: httpx.AsyncClient | None = None,
        overrides: dict[tuple[str, str], ChannelPublisherPort] | None = None,
    ) -> None:
        """Wire the session/http client; resolve gateways lazily on first use."""
        self._session = session
        self._http_client = http_client
        self._cache: dict[tuple[str, str], ChannelPublisherPort] = dict(overrides or {})

    def get(self, platform: str, *, provider: str = "direct") -> ChannelPublisherPort:
        """Return the publisher for ``(platform, provider)``.

        Raises:
            ValueError: If ``platform`` is not one of the supported strings.
        """
        if platform not in _SUPPORTED_PLATFORMS:
            raise ValueError(
                f"Unsupported platform {platform!r}; expected one of {_SUPPORTED_PLATFORMS}"
            )
        key = (platform, provider)
        if key not in self._cache:
            self._cache[key] = self._resolve(platform, provider)
        return self._cache[key]

    def _resolve(self, platform: str, provider: str) -> ChannelPublisherPort:
        """Build the gateway through the channels dispatcher, or a stub on failure."""
        if self._session is None:
            return StubChannelPublisher(
                platform, reason="ChannelPublisherFactory has no database session"
            )
        try:
            from modules.channels.shared.interface_adapters.factory import (
                PublisherDispatcher,
            )

            dispatcher = PublisherDispatcher(session=self._session, http_client=self._http_client)
            # The channels and scheduler ports are structurally identical ABCs.
            return cast(
                ChannelPublisherPort,
                dispatcher.for_platform(platform, provider),  # type: ignore[arg-type]
            )
        except Exception as exc:  # noqa: BLE001 — degrade to a recorded failure
            logger.warning(
                "scheduler.publisher.resolve_failed",
                platform=platform,
                provider=provider,
                error=str(exc),
            )
            return StubChannelPublisher(
                platform,
                reason=f"No publisher for platform={platform!r} provider={provider!r}: {exc}",
            )
