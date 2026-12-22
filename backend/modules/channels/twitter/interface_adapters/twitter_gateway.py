"""Twitter / X gateway — full implementation of OAuth + Publisher ports.

Layer 3. Implements:

* :class:`ChannelOAuthPort` — OAuth 2.0 + PKCE handshake (§8.4).
* :class:`ChannelPublisherPort` — POSTs to ``/2/tweets`` (with optional v1.1
  media upload + threading) once the per-channel rate limit has been
  consumed via :class:`RedisRateLimiter`.

All HTTP calls flow through a shared :class:`httpx.AsyncClient` so OTel
auto-instrumentation captures spans automatically.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.exceptions import RateLimitError, UpstreamError
from core.rate_limit import RedisRateLimiter
from core.redis_client import get_redis
from core.telemetry import get_logger
from modules.channels.shared.entities.channel import Channel
from modules.channels.shared.entities.exceptions import (
    OAuthCallbackError,
    TokenRefreshFailedError,
)
from modules.channels.shared.frameworks.orm_models import ChannelORM
from modules.channels.shared.use_cases.ports import (
    ChannelOAuthPort,
    ChannelPublisherPort,
    OAuthTokens,
    PublishResult,
)

logger = get_logger(__name__)

# ---- Endpoints (§8.4) -------------------------------------------------------

AUTHORIZE_URL = "https://twitter.com/i/oauth2/authorize"
TOKEN_URL = "https://api.twitter.com/2/oauth2/token"
TWEETS_URL = "https://api.twitter.com/2/tweets"
USERS_ME_URL = "https://api.twitter.com/2/users/me"
REVOKE_URL = "https://api.twitter.com/2/oauth2/revoke"
MEDIA_UPLOAD_URL = "https://upload.twitter.com/1.1/media/upload.json"

DEFAULT_SCOPES: tuple[str, ...] = (
    "tweet.read",
    "tweet.write",
    "users.read",
    "offline.access",
)

# Rate limit windows per §8 / ADR-006.
_TIER_LIMITS: dict[str, int] = {
    "free": 17,
    "basic": 100,
    # Pro publishes well beyond our scope — guard with a high ceiling.
    "pro": 1000,
}
_RATE_WINDOW_SECONDS = 86_400  # 24-hour rolling window
_HTTP_TIMEOUT = httpx.Timeout(30.0)


def _utcnow() -> datetime:
    """Helper for unit tests to freeze time without monkeypatching ``datetime``."""
    return datetime.now(UTC)


def _pkce_challenge_for(verifier: str) -> str:
    """Return the S256 PKCE challenge for ``verifier``."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _basic_auth_header(client_id: str, client_secret: str) -> str:
    """Build the HTTP Basic header value used by Twitter's confidential client."""
    raw = f"{client_id}:{client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _parse_rate_limit_reset_header(headers: httpx.Headers) -> int | None:
    """Translate Twitter's ``x-rate-limit-reset`` (epoch seconds) to retry-after."""
    raw = headers.get("x-rate-limit-reset")
    if raw is None:
        return None
    try:
        reset_epoch = int(raw)
    except ValueError:
        return None
    delta = reset_epoch - int(_utcnow().timestamp())
    return max(delta, 1)


def _parse_retry_after(headers: httpx.Headers) -> int | None:
    """Translate ``Retry-After`` to integer seconds (falling back to reset header)."""
    raw = headers.get("retry-after")
    if raw is not None:
        try:
            return max(int(raw), 1)
        except ValueError:
            pass
    return _parse_rate_limit_reset_header(headers)


class TwitterGateway(ChannelOAuthPort, ChannelPublisherPort):
    """Twitter / X concrete gateway. Implements both OAuth and Publisher ports.

    Construction is intentionally tolerant: the same class is instantiated by
    :class:`OAuthDispatcher` (no DB session needed) and by
    :class:`PublisherDispatcher` (session required). Methods that need a
    session raise a clear error if it wasn't provided.

    Args:
        session: Optional async SQLAlchemy session (publisher path only).
        http_client: Optional shared :class:`httpx.AsyncClient`. When ``None``
            a fresh client is created per call (used in tests).
        rate_limiter: Optional injected limiter (defaults to a singleton
            wrapping the shared Redis client).
    """

    def __init__(
        self,
        *,
        session: AsyncSession | None = None,
        http_client: httpx.AsyncClient | None = None,
        rate_limiter: RedisRateLimiter | None = None,
    ) -> None:
        self._session = session
        self._http = http_client
        self._rate_limiter = rate_limiter

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_rate_limiter(self) -> RedisRateLimiter:
        """Lazy-initialise the rate limiter using the shared Redis client."""
        if self._rate_limiter is None:
            self._rate_limiter = RedisRateLimiter(get_redis())
        return self._rate_limiter

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Execute an HTTP request through the cached client (or a fresh one)."""
        if self._http is not None:
            return await self._http.request(
                method, url, headers=headers, data=data, json=json, files=files
            )
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            return await client.request(
                method, url, headers=headers, data=data, json=json, files=files
            )

    # ------------------------------------------------------------------
    # ChannelOAuthPort
    # ------------------------------------------------------------------

    async def build_authorize_url(
        self,
        state: str,
        code_verifier: str | None,
        tenant_id: str | None = None,
    ) -> str:
        """Return the Twitter hosted-authorize URL.

        PKCE is required by Twitter's OAuth2 flow. We pass ``code_verifier``
        through :func:`_pkce_challenge_for` to build the S256 challenge.
        ``tenant_id`` is ignored — Twitter is a direct (non-provider) flow.
        """
        if not code_verifier:
            raise ValueError("Twitter OAuth 2.0 requires a PKCE code_verifier")
        params = {
            "response_type": "code",
            "client_id": settings.twitter_client_id,
            "redirect_uri": settings.twitter_redirect_uri,
            "scope": " ".join(DEFAULT_SCOPES),
            "state": state,
            "code_challenge": _pkce_challenge_for(code_verifier),
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZE_URL}?{urlencode(params)}"

    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Exchange an authorization code for an :class:`OAuthTokens` bundle."""
        if not code_verifier:
            raise OAuthCallbackError("Missing PKCE code_verifier")

        client_id = settings.twitter_client_id
        client_secret = settings.twitter_client_secret.get_secret_value()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": _basic_auth_header(client_id, client_secret),
        }
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.twitter_redirect_uri,
            "code_verifier": code_verifier,
            "client_id": client_id,
        }
        try:
            response = await self._request("POST", TOKEN_URL, headers=headers, data=data)
        except httpx.HTTPError as exc:
            raise OAuthCallbackError(f"Twitter token exchange transport error: {exc}") from exc

        if response.status_code >= 400:
            logger.warning(
                "twitter.oauth.exchange_code.failed",
                status=response.status_code,
                body=response.text[:300],
            )
            raise OAuthCallbackError(
                f"Twitter token exchange returned {response.status_code}: {response.text[:300]}"
            )

        payload = response.json()
        tokens = self._build_tokens(payload)

        # Fetch /users/me so we can store external_account_id + display name.
        me = await self._fetch_me(tokens.access_token)
        return OAuthTokens(
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            expires_at=tokens.expires_at,
            scopes=tokens.scopes,
            external_account_id=me.get("id", ""),
            display_name=me.get("name") or me.get("username"),
            avatar_url=me.get("profile_image_url"),
        )

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Exchange a refresh token for a fresh access/refresh token pair."""
        client_id = settings.twitter_client_id
        client_secret = settings.twitter_client_secret.get_secret_value()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": _basic_auth_header(client_id, client_secret),
        }
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        }
        try:
            response = await self._request("POST", TOKEN_URL, headers=headers, data=data)
        except httpx.HTTPError as exc:
            raise TokenRefreshFailedError(f"Twitter token refresh transport error: {exc}") from exc

        if response.status_code >= 400:
            raise TokenRefreshFailedError(
                f"Twitter refresh returned {response.status_code}: {response.text[:300]}"
            )
        return self._build_tokens(response.json())

    async def revoke(self, access_token: str) -> None:
        """Best-effort revocation of an access token."""
        client_id = settings.twitter_client_id
        client_secret = settings.twitter_client_secret.get_secret_value()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": _basic_auth_header(client_id, client_secret),
        }
        data = {"token": access_token, "token_type_hint": "access_token"}
        try:
            await self._request("POST", REVOKE_URL, headers=headers, data=data)
        except httpx.HTTPError as exc:
            logger.warning("twitter.oauth.revoke.failed", error=str(exc))

    # ------------------------------------------------------------------
    # ChannelPublisherPort
    # ------------------------------------------------------------------

    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Publish a single ``post_channels`` row to Twitter.

        Strategy:

        1. Load the ``post_channel`` row joined with its post + channel.
        2. Build the tweet body from ``post.content["twitter"]``.
        3. Upload media (if any) to v1.1 ``media/upload.json``.
        4. Consume one rate-limit slot via :class:`RedisRateLimiter`.
        5. ``POST /2/tweets`` and translate the result into
           :class:`PublishResult`.
        """
        if self._session is None:
            return PublishResult(
                success=False,
                error="TwitterGateway requires a session for publishing",
            )

        try:
            post, channel, media_assets, _post_channel = await self._load_publish_context(
                post_channel_id
            )
        except UpstreamError as exc:
            return PublishResult(success=False, error=str(exc.detail))

        variant = (post.content or {}).get("twitter") or {}
        text = variant.get("text") or ""
        reply_to_tweet_id = variant.get("reply_to_tweet_id")

        if not text and not media_assets:
            return PublishResult(
                success=False,
                error="No Twitter content variant on post.content['twitter']",
            )

        # Rate limit BEFORE network egress.
        tier = (channel.twitter_tier or "free").lower()
        limit = _TIER_LIMITS.get(tier, _TIER_LIMITS["free"])
        try:
            await self._get_rate_limiter().check_and_consume(
                key=f"rl:twitter:{channel.id}",
                limit=limit,
                window_seconds=_RATE_WINDOW_SECONDS,
                platform="twitter",
            )
        except RateLimitError as exc:
            return PublishResult(
                success=False,
                error="Local rate limit exceeded",
                retry_after=exc.retry_after_seconds,
            )

        # Upload media first — Twitter expects v1.1 media_ids to be passed
        # alongside the v2 tweet.
        media_ids: list[str] = []
        for asset in media_assets:
            try:
                media_id = await self._upload_media(channel.access_token, asset)
                media_ids.append(media_id)
            except UpstreamError as exc:
                return PublishResult(success=False, error=str(exc.detail))

        payload: dict[str, Any] = {}
        if text:
            payload["text"] = text
        if media_ids:
            payload["media"] = {"media_ids": media_ids}
        if reply_to_tweet_id:
            payload["reply"] = {"in_reply_to_tweet_id": str(reply_to_tweet_id)}

        headers = {
            "Authorization": f"Bearer {channel.access_token}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._request("POST", TWEETS_URL, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "twitter.publish.transport_error",
                channel_id=str(channel.id),
                post_channel_id=str(post_channel_id),
                error=str(exc),
            )
            return PublishResult(success=False, error=f"Transport error: {exc}")

        if response.status_code == 429:
            retry_after = _parse_retry_after(response.headers) or 60
            logger.info(
                "twitter.publish.rate_limited",
                channel_id=str(channel.id),
                retry_after=retry_after,
            )
            return PublishResult(
                success=False,
                error="Twitter returned 429",
                retry_after=retry_after,
            )

        if response.status_code in (401, 403):
            logger.warning(
                "twitter.publish.auth_failed",
                channel_id=str(channel.id),
                status=response.status_code,
                body=response.text[:300],
            )
            return PublishResult(
                success=False,
                error=f"Twitter rejected publish ({response.status_code}): {response.text[:200]}",
            )

        if response.status_code >= 400:
            return PublishResult(
                success=False,
                error=f"Twitter returned {response.status_code}: {response.text[:300]}",
            )

        body = response.json()
        tweet = body.get("data") or {}
        tweet_id = tweet.get("id")
        if not tweet_id:
            return PublishResult(
                success=False,
                error=f"Malformed Twitter response: {body}",
            )

        url = (
            f"https://twitter.com/{channel.external_account_id}/status/{tweet_id}"
            if channel.external_account_id
            else f"https://twitter.com/i/web/status/{tweet_id}"
        )
        return PublishResult(
            success=True,
            platform_post_id=str(tweet_id),
            platform_url=url,
        )

    # ------------------------------------------------------------------
    # Internal: data loading + media + token mapping
    # ------------------------------------------------------------------

    async def _load_publish_context(
        self, post_channel_id: UUID
    ) -> tuple[Any, Channel, list[Any], Any]:
        """Load the post + channel + media for a given post-channel row.

        Returns:
            ``(post, channel_entity, media_assets, post_channel)``.

        Raises:
            UpstreamError: If the join doesn't resolve cleanly.
        """
        # Inline imports — these live in the ``posts`` / ``media`` modules and
        # are pulled in lazily so the channels package remains importable even
        # if posts/media are mocked out in tests.
        from modules.media.frameworks.orm_models import MediaAssetORM
        from modules.posts.frameworks.orm_models import (
            PostChannelORM,
            PostMediaORM,
            PostORM,
        )

        assert self._session is not None  # noqa: S101 — guarded by caller
        session = self._session

        post_channel = await session.get(PostChannelORM, post_channel_id)
        if post_channel is None:
            raise UpstreamError(f"PostChannel {post_channel_id} not found")

        post = await session.get(PostORM, post_channel.post_id)
        if post is None:
            raise UpstreamError(f"Post {post_channel.post_id} not found")

        channel_orm = await session.get(ChannelORM, post_channel.channel_id)
        if channel_orm is None:
            raise UpstreamError(f"Channel {post_channel.channel_id} not found")

        # Lazy import the repo to decrypt tokens transparently.
        from modules.channels.shared.interface_adapters.repositories import (
            SQLAlchemyChannelRepository,
        )

        channel = SQLAlchemyChannelRepository(session)._to_entity(channel_orm)

        # Load media ordered by position.
        stmt = (
            select(MediaAssetORM, PostMediaORM.position)
            .join(PostMediaORM, PostMediaORM.media_id == MediaAssetORM.id)
            .where(PostMediaORM.post_id == post.id)
            .order_by(PostMediaORM.position)
        )
        result = await session.execute(stmt)
        media_assets = [row[0] for row in result.all()]

        return post, channel, media_assets, post_channel

    async def _upload_media(self, access_token: str, asset: Any) -> str:
        """Upload one media asset to Twitter's v1.1 endpoint and return its id.

        The asset has a CDN URL we can re-stream; we don't pull bytes through
        the worker in production but we do here for correctness — the asset
        size cap for Twitter media upload is small enough to be safe.
        """
        # Fetch bytes from R2's public CDN.
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as fetch_client:
            fetch = await fetch_client.get(asset.cdn_url)
            if fetch.status_code >= 400:
                raise UpstreamError(
                    f"Could not download asset {asset.id} for Twitter: {fetch.status_code}"
                )
            data = fetch.content

        files = {"media": (str(asset.id), data, asset.mime_type)}
        headers = {"Authorization": f"Bearer {access_token}"}
        response = await self._request("POST", MEDIA_UPLOAD_URL, headers=headers, files=files)
        if response.status_code >= 400:
            raise UpstreamError(
                f"Twitter media upload returned {response.status_code}: {response.text[:300]}"
            )
        body = response.json()
        media_id = body.get("media_id_string") or body.get("media_id")
        if not media_id:
            raise UpstreamError(f"Malformed Twitter media upload response: {body}")
        return str(media_id)

    async def _fetch_me(self, access_token: str) -> dict[str, Any]:
        """Fetch ``/2/users/me`` so we can persist account_id + display_name."""
        headers = {"Authorization": f"Bearer {access_token}"}
        params_url = f"{USERS_ME_URL}?user.fields=profile_image_url,name,username"
        try:
            response = await self._request("GET", params_url, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("twitter.users_me.transport_error", error=str(exc))
            return {}
        if response.status_code >= 400:
            logger.warning(
                "twitter.users_me.failed",
                status=response.status_code,
                body=response.text[:200],
            )
            return {}
        return (response.json() or {}).get("data", {}) or {}

    @staticmethod
    def _build_tokens(payload: dict[str, Any]) -> OAuthTokens:
        """Turn a Twitter token response into an :class:`OAuthTokens` DTO."""
        expires_in = payload.get("expires_in")
        expires_at: datetime | None = None
        if isinstance(expires_in, int):
            expires_at = _utcnow() + timedelta(seconds=expires_in)
        scope = payload.get("scope") or ""
        scopes = [s for s in scope.split(" ") if s] if isinstance(scope, str) else []
        return OAuthTokens(
            access_token=str(payload.get("access_token") or ""),
            refresh_token=payload.get("refresh_token"),
            expires_at=expires_at,
            scopes=scopes,
        )
