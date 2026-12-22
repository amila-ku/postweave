"""Post for Me OAuth + publisher + account-sync gateway — Layer 3 (ADR-016).

One class serves every platform Post for Me supports; the dispatcher binds
it to a platform via ``platform=`` (registry key ``("postforme", platform)``).

Workspace scoping
    Post for Me has no tenant concept. We tag every account a workspace
    connects with ``external_id = "postweave-ws:<workspace_id>"`` when we
    create the auth URL, and sync lists accounts filtered by that tag (and
    re-checks it client-side). An account already tagged for a different
    workspace fails to connect at Post for Me ("External Id already exists"),
    which keeps one platform account in one workspace.

Publishing
    Our scheduler stays the source of truth for *when* to publish: at the due
    time we create the post with no ``scheduled_at`` (publish now). The
    post-channel id is sent as the post ``external_id`` so a retry after a
    crash finds the already-created post instead of posting twice. The Post
    for Me post id is persisted on the row before polling
    ``GET /v1/social-post-results``; the ``social.post.result.created``
    webhook reconciles attempts whose poll times out.

Tokens
    Platform tokens stay at Post for Me. List responses include
    ``access_token`` / ``refresh_token`` fields; this gateway never reads or
    stores them.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.exceptions import UpstreamError
from core.telemetry import get_logger
from modules.channels.shared.entities.channel import Channel, Platform
from modules.channels.shared.entities.exceptions import (
    OAuthCallbackError,
    TokenRefreshFailedError,
)
from modules.channels.shared.use_cases.ports import (
    ChannelOAuthPort,
    ChannelPublisherPort,
    OAuthTokens,
    ProviderAccount,
    ProviderAccountsPort,
    PublishResult,
)

from .postforme_client import PostForMeClient, PostForMeError

logger = get_logger(__name__)

# Our platform literal -> Post for Me platform name.
POSTFORME_PLATFORMS: dict[str, str] = {
    "twitter": "x",
    "instagram": "instagram",
    "facebook": "facebook",
    "tiktok": "tiktok",
}

_WORKSPACE_EXTERNAL_ID_PREFIX = "postweave-ws:"
_PAGE_SIZE = 100
_PENDING_RETRY_AFTER_SECONDS = 60


def workspace_external_id(workspace_id: str) -> str:
    """Return the Post for Me ``external_id`` that tags a workspace's accounts."""
    return f"{_WORKSPACE_EXTERNAL_ID_PREFIX}{workspace_id}"


def _stringify_error(error: Any) -> str:
    """Render Post for Me's free-form ``error`` object as one line of text."""
    if error is None:
        return "Post for Me reported a publish failure"
    if isinstance(error, str):
        return error
    if isinstance(error, dict):
        for key in ("message", "error", "detail"):
            value = error.get(key)
            if isinstance(value, str) and value:
                return value
    try:
        return json.dumps(error, default=str)[:1000]
    except (TypeError, ValueError):
        return str(error)[:1000]


class PostForMeGateway(ChannelOAuthPort, ChannelPublisherPort, ProviderAccountsPort):
    """OAuth, publisher and account-sync ports over the Post for Me API.

    Args:
        platform: Our platform literal (``instagram`` | ``facebook`` |
            ``tiktok`` | ``twitter``).
        session: DB session for publishing (required by ``publish_post_channel``).
        http_client: Shared httpx client (request-scoped dispatcher).
        api_key: Test override for the API key.
        base_url: Test override for the API base URL.
        poll_timeout_seconds: Publish poll budget (settings default).
        poll_interval_seconds: Delay between result polls (settings default).
    """

    def __init__(
        self,
        *,
        platform: Platform,
        session: AsyncSession | None = None,
        http_client: httpx.AsyncClient | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        poll_timeout_seconds: float | None = None,
        poll_interval_seconds: float | None = None,
    ) -> None:
        """Bind the gateway to one platform and optional infrastructure."""
        if platform not in POSTFORME_PLATFORMS:
            raise ValueError(f"Post for Me gateway does not serve platform {platform!r}")
        self._platform = platform
        self._pfm_platform = POSTFORME_PLATFORMS[platform]
        self._session = session
        self._client = PostForMeClient(http_client, api_key=api_key, base_url=base_url)
        self._poll_timeout = (
            poll_timeout_seconds
            if poll_timeout_seconds is not None
            else float(settings.postforme_publish_poll_timeout_seconds)
        )
        self._poll_interval = (
            poll_interval_seconds
            if poll_interval_seconds is not None
            else float(settings.postforme_publish_poll_interval_seconds)
        )

    # ---- ChannelOAuthPort ---------------------------------------------------

    async def build_authorize_url(
        self,
        state: str,
        code_verifier: str | None,
        tenant_id: str | None = None,
    ) -> str:
        """Return a Post for Me auth URL that tags the account with the workspace.

        ``state`` / ``code_verifier`` are not forwarded: Post for Me runs the
        platform OAuth itself, and a Quickstart project cannot carry our state
        through its fixed redirect URL. Workspace binding is enforced by the
        ``external_id`` tag instead (see module docstring and ADR-016).

        Raises:
            OAuthCallbackError: Missing workspace, provider failure, or a
                malformed response.
        """
        if not tenant_id:
            raise OAuthCallbackError("Post for Me connect requires a workspace id")
        body: dict[str, Any] = {
            "platform": self._pfm_platform,
            "external_id": workspace_external_id(tenant_id),
            # "feeds" lets us read post metrics later (analytics, Phase 3).
            "permissions": ["posts", "feeds"],
        }
        platform_data = self._auth_platform_data()
        if platform_data:
            body["platform_data"] = platform_data
        override = settings.postforme_redirect_url_override
        if override:
            body["redirect_url_override"] = override.format(platform=self._platform)
        try:
            payload = await self._client.request("POST", "/v1/social-accounts/auth-url", json=body)
        except PostForMeError as exc:
            raise OAuthCallbackError(f"Post for Me auth-url failed: {exc.message}") from exc
        url = payload.get("url")
        if not isinstance(url, str) or not url:
            raise OAuthCallbackError("Malformed Post for Me auth-url response (no url)")
        return url

    def _auth_platform_data(self) -> dict[str, Any]:
        """Return the per-platform ``platform_data`` required by the auth-url call."""
        if self._platform == "instagram":
            return {"instagram": {"connection_type": settings.postforme_instagram_connection_type}}
        if self._platform == "twitter":
            return {"x": {"connection_type": "oauth2"}}
        return {}

    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Not used — Post for Me channels complete via the sync flow."""
        raise OAuthCallbackError(
            "Post for Me channels do not use authorization-code exchange; "
            "complete the connection via POST /channels/{platform}/sync"
        )

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Health-check the account (the argument is the provider account id).

        Post for Me refreshes platform tokens itself; "refresh" for us means
        confirming the account is still connected there.
        """
        account_id = refresh_token
        if not account_id or not await self.check_health(account_id):
            raise TokenRefreshFailedError(
                f"Post for Me account {account_id or '<empty>'} is not connected"
            )
        return OAuthTokens(
            access_token=account_id,
            refresh_token=None,
            expires_at=None,
            external_account_id=account_id,
        )

    async def revoke(self, access_token: str) -> None:
        """Disconnect the account at Post for Me (argument = provider account id).

        Best-effort per the port contract: a local disconnect must not fail
        because the provider-side call did.
        """
        if not access_token:
            return
        try:
            await self.disconnect_account(access_token)
        except Exception as exc:  # noqa: BLE001 — best-effort revocation
            logger.warning("postforme.revoke_failed", account_id=access_token, error=str(exc))

    # ---- ProviderAccountsPort ----------------------------------------------

    async def list_accounts(self, *, tenant_id: str, network: str) -> list[ProviderAccount]:
        """List the workspace's accounts on this platform, following pagination."""
        if network != self._platform:
            raise ValueError(f"Gateway bound to {self._platform!r}, asked for {network!r}")
        expected = workspace_external_id(tenant_id)
        accounts: list[ProviderAccount] = []
        offset = 0
        while True:
            try:
                payload = await self._client.request(
                    "GET",
                    "/v1/social-accounts",
                    params={
                        "platform": [self._pfm_platform],
                        "external_id": [expected],
                        "offset": offset,
                        "limit": _PAGE_SIZE,
                    },
                )
            except PostForMeError as exc:
                raise UpstreamError(f"Post for Me list accounts failed: {exc.message}") from exc
            items = payload.get("data")
            if not isinstance(items, list):
                raise UpstreamError("Malformed Post for Me accounts response (no data list)")
            for item in items:
                if not isinstance(item, dict):
                    continue
                # Defense in depth: never trust that the server-side filter
                # was applied — another workspace's account must not leak in.
                if item.get("external_id") != expected:
                    logger.warning(
                        "postforme.account_external_id_mismatch", account_id=item.get("id")
                    )
                    continue
                accounts.append(self._to_provider_account(item))
            offset += len(items)
            meta = payload.get("meta") or {}
            total = meta.get("total")
            if not items or not meta.get("next") or (isinstance(total, int) and offset >= total):
                return accounts

    async def disconnect_account(self, account_id: str) -> None:
        """Disconnect at Post for Me (drops its tokens, keeps post history)."""
        try:
            await self._client.request("POST", f"/v1/social-accounts/{account_id}/disconnect")
        except PostForMeError as exc:
            raise UpstreamError(f"Post for Me disconnect failed: {exc.message}") from exc

    async def check_health(self, account_id: str) -> bool:
        """Return ``True`` while Post for Me reports the account ``connected``.

        Raises:
            UpstreamError: On transient failures (5xx / transport), so a blip
                is not mistaken for a lost account.
        """
        try:
            payload = await self._client.request("GET", f"/v1/social-accounts/{account_id}")
        except PostForMeError as exc:
            if exc.status in (401, 403, 404):
                return False
            raise UpstreamError(f"Post for Me account lookup failed: {exc.message}") from exc
        return payload.get("status") == "connected"

    # ---- ChannelPublisherPort ----------------------------------------------

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Publish one post-channel row through Post for Me and poll for the result."""
        if self._session is None:
            return PublishResult(
                success=False, error="Post for Me publisher has no database session"
            )
        try:
            post, channel, media_assets, post_channel_orm = await self._load_publish_context(
                post_channel_id
            )
        except UpstreamError as exc:
            return PublishResult(success=False, error=str(exc))

        account_id = channel.provider_account_id
        if channel.provider != "postforme" or not account_id:
            return PublishResult(
                success=False,
                error="Channel is not linked to a Post for Me account — reconnect the channel",
            )

        variant = (post.content or {}).get(self._platform) or {}
        if not isinstance(variant, dict):
            variant = {}
        caption = str(variant.get("text") or variant.get("caption") or "")

        media: list[dict[str, str]] = []
        for asset in media_assets:
            url = asset.cdn_url or ""
            if not url.startswith("https://"):
                return PublishResult(
                    success=False,
                    error=(
                        f"Media asset {asset.id} has no public HTTPS URL; "
                        "Post for Me fetches media server-side"
                    ),
                )
            media.append({"url": url})

        if not caption and not media:
            return PublishResult(
                success=False,
                error=f"No {self._platform} content variant on post {post.id}",
            )

        try:
            pfm_post_id = post_channel_orm.provider_post_id or await self._find_post_by_external_id(
                str(post_channel_id)
            )
            if not pfm_post_id:
                pfm_post_id = await self._create_post(
                    post_channel_id=post_channel_id,
                    account_id=account_id,
                    caption=caption,
                    media=media,
                    overrides=variant.get("postforme"),
                )
        except PostForMeError as exc:
            return self._map_error(exc, provider_post_id=post_channel_orm.provider_post_id)

        if post_channel_orm.provider_post_id != pfm_post_id:
            # Persist before polling so retries and webhooks can reconcile even
            # if this worker dies mid-poll (same session / identity-map row).
            post_channel_orm.provider_post_id = pfm_post_id
            await self._session.flush()
        return await self._await_result(pfm_post_id, account_id)

    # ---- Internals ----------------------------------------------------------

    async def _find_post_by_external_id(self, external_id: str) -> str | None:
        """Return the id of a post already created for this post-channel, if any."""
        payload = await self._client.request(
            "GET",
            "/v1/social-posts",
            params={"external_id": [external_id], "limit": 1},
        )
        items = payload.get("data") or []
        if items and isinstance(items[0], dict) and items[0].get("id"):
            return str(items[0]["id"])
        return None

    async def _create_post(
        self,
        *,
        post_channel_id: UUID,
        account_id: str,
        caption: str,
        media: list[dict[str, str]],
        overrides: Any,
    ) -> str:
        """Create an immediate (unscheduled) post for one account; return its id."""
        body: dict[str, Any] = {
            "caption": caption,
            "social_accounts": [account_id],
            "external_id": str(post_channel_id),
        }
        if media:
            body["media"] = media
        # Optional per-platform options (e.g. TikTok privacy_status, Instagram
        # placement) live under post.content[<platform>]["postforme"].
        if isinstance(overrides, dict) and overrides:
            body["platform_configurations"] = {self._pfm_platform: overrides}
        created = await self._client.request("POST", "/v1/social-posts", json=body)
        pfm_post_id = created.get("id")
        if not pfm_post_id:
            raise PostForMeError("Malformed Post for Me create-post response (no id)")
        logger.info(
            "postforme.post_created",
            post_channel_id=str(post_channel_id),
            provider_post_id=str(pfm_post_id),
            platform=self._platform,
        )
        return str(pfm_post_id)

    async def _get_result(self, pfm_post_id: str, account_id: str) -> dict[str, Any] | None:
        """Return the post result for our account, or ``None`` while processing."""
        payload = await self._client.request(
            "GET",
            "/v1/social-post-results",
            params={"post_id": [pfm_post_id], "social_account_id": [account_id], "limit": 1},
        )
        for item in payload.get("data") or []:
            if isinstance(item, dict) and item.get("social_account_id") in (None, account_id):
                return item
        return None

    async def _await_result(self, pfm_post_id: str, account_id: str) -> PublishResult:
        """Poll for the post result until it exists or the budget runs out."""
        waited = 0.0
        while True:
            try:
                result = await self._get_result(pfm_post_id, account_id)
            except PostForMeError as exc:
                return self._map_error(exc, provider_post_id=pfm_post_id)
            if result is not None:
                return self.result_to_publish_result(pfm_post_id, result)
            if waited >= self._poll_timeout:
                return PublishResult(
                    success=False,
                    error=(
                        f"Post for Me still processing after {self._poll_timeout:.0f}s "
                        f"(post {pfm_post_id}); the webhook will reconcile it"
                    ),
                    retry_after=_PENDING_RETRY_AFTER_SECONDS,
                    provider_post_id=pfm_post_id,
                )
            await asyncio.sleep(self._poll_interval)
            waited += self._poll_interval or 1.0

    @staticmethod
    def result_to_publish_result(pfm_post_id: str, result: dict[str, Any]) -> PublishResult:
        """Map a ``SocialPostResultDto`` onto the scheduler's :class:`PublishResult`."""
        platform_data = result.get("platform_data") or {}
        if not isinstance(platform_data, dict):
            platform_data = {}
        if result.get("success") is True:
            platform_post_id = platform_data.get("id") or result.get("id") or pfm_post_id
            return PublishResult(
                success=True,
                platform_post_id=str(platform_post_id),
                platform_url=platform_data.get("url"),
                provider_post_id=pfm_post_id,
            )
        return PublishResult(
            success=False,
            error=_stringify_error(result.get("error")),
            provider_post_id=pfm_post_id,
        )

    @staticmethod
    def _map_error(exc: PostForMeError, *, provider_post_id: str | None) -> PublishResult:
        """Translate a :class:`PostForMeError` into a scheduler result."""
        retriable = exc.status is None or exc.status >= 500 or exc.status in (409, 429)
        if exc.code == "not_configured":
            retriable = False
        return PublishResult(
            success=False,
            error=exc.message,
            retry_after=(exc.retry_after or 60) if retriable else None,
            provider_post_id=provider_post_id,
        )

    async def _load_publish_context(
        self, post_channel_id: UUID
    ) -> tuple[Any, Channel, list[Any], Any]:
        """Load post + channel + ordered media (mirrors ``TwitterGateway``).

        Returns:
            ``(post, channel_entity, media_assets, post_channel_orm)``.

        Raises:
            UpstreamError: If the rows don't resolve.
        """
        from modules.channels.shared.frameworks.orm_models import ChannelORM
        from modules.channels.shared.interface_adapters.repositories import (
            SQLAlchemyChannelRepository,
        )
        from modules.media.frameworks.orm_models import MediaAssetORM
        from modules.posts.frameworks.orm_models import (
            PostChannelORM,
            PostMediaORM,
            PostORM,
        )

        assert self._session is not None  # noqa: S101 — guarded by caller
        session = self._session

        post_channel_orm = await session.get(PostChannelORM, post_channel_id)
        if post_channel_orm is None:
            raise UpstreamError(f"PostChannel {post_channel_id} not found")
        post = await session.get(PostORM, post_channel_orm.post_id)
        if post is None:
            raise UpstreamError(f"Post {post_channel_orm.post_id} not found")
        channel_orm = await session.get(ChannelORM, post_channel_orm.channel_id)
        if channel_orm is None:
            raise UpstreamError(f"Channel {post_channel_orm.channel_id} not found")
        channel = SQLAlchemyChannelRepository(session)._to_entity(channel_orm)

        stmt = (
            select(MediaAssetORM, PostMediaORM.position)
            .join(PostMediaORM, PostMediaORM.media_id == MediaAssetORM.id)
            .where(PostMediaORM.post_id == post.id)
            .order_by(PostMediaORM.position)
        )
        result = await session.execute(stmt)
        media_assets = [row[0] for row in result.all()]
        return post, channel, media_assets, post_channel_orm

    @staticmethod
    def _to_provider_account(item: dict[str, Any]) -> ProviderAccount:
        """Map a ``SocialAccountDto`` to :class:`ProviderAccount` (tokens ignored)."""
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        user_id = item.get("user_id")
        return ProviderAccount(
            id=str(item.get("id")),
            network=str(item.get("platform") or ""),
            username=item.get("username"),
            nickname=metadata.get("display_name"),
            profile_picture_url=item.get("profile_photo_url"),
            network_unique_id=str(user_id) if user_id else None,
            is_active=item.get("status") == "connected",
        )
