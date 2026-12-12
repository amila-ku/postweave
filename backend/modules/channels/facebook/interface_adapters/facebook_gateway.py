"""Facebook DIRECT gateway placeholder — Layer 3 (ADR-016).

Registered in the dispatcher as ``("direct", "facebook")``. Facebook currently
connects and publishes through Post for Me (see ``CHANNEL_PROVIDER_ROUTING``),
so nothing routes here until a direct integration is built and the routing
for ``facebook`` is flipped to ``direct``. Fill in these methods following
``twitter_gateway.py``; the ports, dispatcher, scheduler and refresh cron
need no other change.

Every method raises ``NotImplementedError`` until then. The class must stay
importable so the dispatchers can list it.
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

_NOT_IMPLEMENTED_MSG = (
    "Direct Facebook integration is not implemented yet — route facebook through "
    "Post for Me via CHANNEL_PROVIDER_ROUTING (ADR-016)"
)

RATE_LIMIT_PER_HOUR = 200


class FacebookGateway(ChannelOAuthPort, ChannelPublisherPort):
    """Facebook OAuth + publish stub.

    Args:
        session: Unused (stub).
        http_client: Unused (stub).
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

    async def build_authorize_url(
        self,
        state: str,
        code_verifier: str | None,
        tenant_id: str | None = None,
    ) -> str:
        """Stub: raise immediately — direct integration not built yet (ADR-016)."""
        logger.warning("channels.facebook.stub_invoked", method="build_authorize_url")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Stub: raise immediately — direct integration not built yet (ADR-016)."""
        logger.warning("channels.facebook.stub_invoked", method="exchange_code")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Stub: raise immediately — direct integration not built yet (ADR-016)."""
        logger.warning("channels.facebook.stub_invoked", method="refresh")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def revoke(self, access_token: str) -> None:
        """Stub: raise immediately — direct integration not built yet (ADR-016)."""
        logger.warning("channels.facebook.stub_invoked", method="revoke")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    # ChannelPublisherPort ---------------------------------------------------

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Stub: raise immediately — direct integration not built yet (ADR-016)."""
        logger.warning(
            "channels.facebook.stub_invoked",
            method="publish_post_channel",
            post_channel_id=str(post_channel_id),
        )
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)
