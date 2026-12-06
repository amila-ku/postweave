"""Instagram gateway stub — Layer 3.

Port-only placeholder. Every method raises ``NotImplementedError`` with a
clear pointer to the relevant ADRs/sections. The class **must** stay
importable so :class:`OAuthDispatcher` can list it without crashing.

Phase 1 scope only covers Twitter publishing; Instagram OAuth and publishing
are scheduled for Phase 2 (§8.1, ADR-006 for rate limits, ADR-007 for
refresh windows).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.telemetry import get_logger
from modules.channels.shared.use_cases.ports import (
    ChannelOAuthPort,
    ChannelPublisherPort,
    OAuthTokens,
    PublishResult,
)

logger = get_logger(__name__)

_NOT_IMPLEMENTED_MSG = "Instagram integration is not yet implemented — see ADR-013"

# Per-token rate limit (§8.1) — surfaced as a constant so the dispatcher and
# observability layer can show the expected ceiling even before the gateway
# is wired up.
RATE_LIMIT_PER_HOUR = 25


class InstagramGateway(ChannelOAuthPort, ChannelPublisherPort):
    """Instagram OAuth + publish stub.

    Args:
        session: Unused (stub) — kept for parity with the publisher dispatcher
            instantiation signature.
        http_client: Unused (stub) — kept for parity with the OAuth dispatcher.
    """

    def __init__(
        self,
        *,
        session: AsyncSession | None = None,
        http_client: httpx.AsyncClient | None = None,
        **_: Any,
    ) -> None:
        self._session = session
        self._http = http_client

    # ChannelOAuthPort -------------------------------------------------------

    def build_authorize_url(self, state: str, code_verifier: str | None) -> str:
        """Stub: raise immediately — Phase 2 work."""
        logger.warning("channels.instagram.stub_invoked", method="build_authorize_url")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Stub: raise immediately — Phase 2 work."""
        logger.warning("channels.instagram.stub_invoked", method="exchange_code")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Stub: raise immediately — Phase 2 work."""
        logger.warning("channels.instagram.stub_invoked", method="refresh")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def revoke(self, access_token: str) -> None:
        """Stub: raise immediately — Phase 2 work."""
        logger.warning("channels.instagram.stub_invoked", method="revoke")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    # ChannelPublisherPort ---------------------------------------------------

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Stub: raise immediately — Phase 2 work."""
        logger.warning(
            "channels.instagram.stub_invoked",
            method="publish_post_channel",
            post_channel_id=str(post_channel_id),
        )
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)
