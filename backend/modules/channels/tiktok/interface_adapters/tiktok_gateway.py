"""TikTok gateway stub — Layer 3.

Port-only placeholder. Per ADR-013 TikTok publishing requires app review
(2-4 week lead time) and a two-phase async upload flow. Phase 1 leaves the
class importable so the dispatcher can list it, but every method raises
``NotImplementedError`` until app review is approved.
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

_NOT_IMPLEMENTED_MSG = "TikTok integration is not yet implemented — see ADR-013"


class TikTokGateway(ChannelOAuthPort, ChannelPublisherPort):
    """TikTok OAuth + publish stub.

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

    def build_authorize_url(self, state: str, code_verifier: str | None) -> str:
        """Stub: raise immediately — pending TikTok app review."""
        logger.warning("channels.tiktok.stub_invoked", method="build_authorize_url")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Stub: raise immediately — pending TikTok app review."""
        logger.warning("channels.tiktok.stub_invoked", method="exchange_code")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Stub: raise immediately — pending TikTok app review."""
        logger.warning("channels.tiktok.stub_invoked", method="refresh")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    async def revoke(self, access_token: str) -> None:
        """Stub: raise immediately — pending TikTok app review."""
        logger.warning("channels.tiktok.stub_invoked", method="revoke")
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)

    # ChannelPublisherPort ---------------------------------------------------

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Stub: raise immediately — pending TikTok app review."""
        logger.warning(
            "channels.tiktok.stub_invoked",
            method="publish_post_channel",
            post_channel_id=str(post_channel_id),
        )
        raise NotImplementedError(_NOT_IMPLEMENTED_MSG)
