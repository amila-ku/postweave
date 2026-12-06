"""Channel publisher factory — Layer 3.

Resolves a platform string to the concrete :class:`ChannelPublisherPort`
implementation. The Twitter gateway lives in the channels module; the
remaining platforms fall back to :class:`StubChannelPublisher` until those
modules are wired up.

Imports of channels-module classes are lazy and tolerant: if the channels
agent has not landed a gateway yet we log a warning and fall back to the
stub. This keeps the scheduler module compilable in isolation.
"""

from __future__ import annotations

from uuid import UUID

from core.telemetry import get_logger

from ..use_cases.ports import (
    ChannelPublisherFactoryPort,
    ChannelPublisherPort,
    PublishResult,
)

logger = get_logger(__name__)


_SUPPORTED_PLATFORMS = ("instagram", "facebook", "tiktok", "twitter")


class StubChannelPublisher(ChannelPublisherPort):
    """Default publisher used while a channel module's gateway is unfinished.

    Returns a non-retriable failure so the scheduler records FAILED rather
    than retrying forever. Exists primarily so the scheduler can be wired
    up end-to-end before all four platform gateways land.
    """

    def __init__(self, platform: str, *, reason: str | None = None) -> None:
        """Capture the platform and a human-readable reason for logging."""
        self._platform = platform
        self._reason = reason or (
            f"No publisher implementation available for platform={platform!r}"
        )

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Return a permanent failure (no retry hint)."""
        logger.warning(
            "scheduler.publisher.stub_invoked",
            platform=self._platform,
            post_channel_id=str(post_channel_id),
            reason=self._reason,
        )
        raise NotImplementedError(self._reason)


class ChannelPublisherFactory(ChannelPublisherFactoryPort):
    """Lazy-import platform-to-publisher factory.

    The factory is constructed per-request from DI. For Twitter it
    instantiates the channels module's gateway (which itself requires DI of
    repositories + an httpx client). For the other three platforms it returns
    :class:`StubChannelPublisher`.

    Args:
        twitter_publisher: Optional pre-built Twitter publisher. When ``None``
            the factory attempts a lazy import of
            ``modules.channels.twitter.interface_adapters.twitter_gateway:TwitterGateway``
            and falls back to the stub if it is not yet available.
        stub_overrides: Optional pre-built publisher overrides keyed by
            platform, useful for testing.
    """

    def __init__(
        self,
        *,
        twitter_publisher: ChannelPublisherPort | None = None,
        stub_overrides: dict[str, ChannelPublisherPort] | None = None,
    ) -> None:
        """Wire optional pre-built publishers; otherwise lazy-resolve on first use."""
        self._cache: dict[str, ChannelPublisherPort] = dict(stub_overrides or {})
        if twitter_publisher is not None:
            self._cache.setdefault("twitter", twitter_publisher)

    def get(self, platform: str) -> ChannelPublisherPort:
        """Return the publisher for ``platform``.

        Raises:
            ValueError: If ``platform`` is not one of the supported strings.
        """
        if platform not in _SUPPORTED_PLATFORMS:
            raise ValueError(
                f"Unsupported platform {platform!r}; expected one of {_SUPPORTED_PLATFORMS}"
            )
        if platform in self._cache:
            return self._cache[platform]

        if platform == "twitter":
            publisher = self._resolve_twitter()
        else:
            publisher = StubChannelPublisher(platform)

        self._cache[platform] = publisher
        return publisher

    @staticmethod
    def _resolve_twitter() -> ChannelPublisherPort:
        """Attempt to import the real Twitter gateway; fall back to stub on ImportError."""
        try:  # pragma: no cover - exercised in integration once gateway lands
            from modules.channels.twitter.interface_adapters.twitter_gateway import (  # type: ignore[import-not-found]
                TwitterGateway,
            )
        except ImportError as exc:
            logger.warning(
                "scheduler.publisher.twitter_unavailable",
                error=str(exc),
                fallback="StubChannelPublisher",
            )
            return StubChannelPublisher(
                "twitter",
                reason=f"TwitterGateway import failed: {exc}",
            )
        try:
            return TwitterGateway()  # type: ignore[call-arg]
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "scheduler.publisher.twitter_construct_failed",
                error=str(exc),
            )
            return StubChannelPublisher(
                "twitter",
                reason=f"TwitterGateway construction failed: {exc}",
            )
