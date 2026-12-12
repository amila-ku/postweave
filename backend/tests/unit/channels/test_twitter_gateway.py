"""Unit tests for :class:`TwitterGateway`.

Uses :mod:`respx` to mock the httpx calls. The rate limiter, Redis, and DB
are stubbed — these tests do not require any I/O.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import respx

from core.exceptions import RateLimitError
from core.rate_limit import RateLimitDecision
from modules.channels.shared.entities.channel import Channel
from modules.channels.shared.use_cases.ports import PublishResult
from modules.channels.twitter.interface_adapters.twitter_gateway import (
    AUTHORIZE_URL,
    MEDIA_UPLOAD_URL,
    TOKEN_URL,
    TWEETS_URL,
    USERS_ME_URL,
    TwitterGateway,
    _pkce_challenge_for,
)


def _always_allow_limiter() -> AsyncMock:
    """A rate limiter that always allows, useful for happy-path tests."""
    limiter = AsyncMock()
    limiter.check_and_consume = AsyncMock(
        return_value=RateLimitDecision(allowed=True, used=1, limit=17, retry_after_seconds=0)
    )
    return limiter


def _channel(*, twitter_tier: str | None = "free") -> Channel:
    """Build a Channel entity matching what the publisher path needs."""
    return Channel(
        id=uuid4(),
        workspace_id=uuid4(),
        platform="twitter",
        external_account_id="acct123",
        access_token="atok",
        refresh_token="rtok",
        twitter_tier=twitter_tier,  # type: ignore[arg-type]
    )


# ---- Build authorize URL ----------------------------------------------------


@pytest.mark.asyncio
async def test_build_authorize_url_includes_pkce_and_state() -> None:
    """Verifier is used to compute the S256 challenge embedded in the URL."""
    gateway = TwitterGateway()
    url = await gateway.build_authorize_url(state="ST", code_verifier="abcdef")
    assert url.startswith(AUTHORIZE_URL)
    assert "state=ST" in url
    assert "code_challenge_method=S256" in url
    assert f"code_challenge={_pkce_challenge_for('abcdef')}" in url


@pytest.mark.asyncio
async def test_build_authorize_url_requires_verifier() -> None:
    """A missing verifier is a programmer error (Twitter mandates PKCE)."""
    gateway = TwitterGateway()
    with pytest.raises(ValueError):
        await gateway.build_authorize_url(state="ST", code_verifier=None)


# ---- Exchange code ----------------------------------------------------------


@pytest.mark.asyncio
async def test_exchange_code_returns_tokens_and_account() -> None:
    """Happy path: token endpoint + users/me both succeed."""
    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TOKEN_URL).respond(
            200,
            json={
                "access_token": "AT",
                "refresh_token": "RT",
                "expires_in": 7200,
                "scope": "tweet.read tweet.write users.read offline.access",
                "token_type": "bearer",
            },
        )
        router.get(USERS_ME_URL).respond(
            200,
            json={
                "data": {
                    "id": "12345",
                    "name": "Alice",
                    "username": "alice",
                    "profile_image_url": "https://example/a.png",
                }
            },
        )

        gateway = TwitterGateway(http_client=client)
        tokens = await gateway.exchange_code(code="C", code_verifier="V")
        assert tokens.access_token == "AT"
        assert tokens.refresh_token == "RT"
        assert tokens.external_account_id == "12345"
        assert tokens.display_name == "Alice"
        assert tokens.expires_at is not None
        assert tokens.expires_at > datetime.now(UTC)
        assert tokens.scopes == [
            "tweet.read",
            "tweet.write",
            "users.read",
            "offline.access",
        ]


@pytest.mark.asyncio
async def test_exchange_code_returns_error_on_4xx() -> None:
    """A non-2xx token response surfaces as OAuthCallbackError."""
    from modules.channels.shared.entities.exceptions import OAuthCallbackError

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TOKEN_URL).respond(400, json={"error": "invalid_request"})
        gateway = TwitterGateway(http_client=client)
        with pytest.raises(OAuthCallbackError):
            await gateway.exchange_code(code="C", code_verifier="V")


# ---- Refresh ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_refresh_returns_new_tokens() -> None:
    """Refresh returns a new token bundle with the rotated refresh_token."""
    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TOKEN_URL).respond(
            200,
            json={
                "access_token": "AT2",
                "refresh_token": "RT2",
                "expires_in": 3600,
                "scope": "tweet.write",
            },
        )
        gateway = TwitterGateway(http_client=client)
        tokens = await gateway.refresh("RT1")
        assert tokens.access_token == "AT2"
        assert tokens.refresh_token == "RT2"
        assert tokens.scopes == ["tweet.write"]


@pytest.mark.asyncio
async def test_refresh_failure_raises_token_refresh_failed() -> None:
    """A 401 from the token endpoint becomes :class:`TokenRefreshFailedError`."""
    from modules.channels.shared.entities.exceptions import TokenRefreshFailedError

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TOKEN_URL).respond(401, json={"error": "invalid_grant"})
        gateway = TwitterGateway(http_client=client)
        with pytest.raises(TokenRefreshFailedError):
            await gateway.refresh("rtok")


# ---- Publish ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_publish_text_only_tweet_returns_platform_ids() -> None:
    """POST /2/tweets returns 201 with an id; we map it into a PublishResult."""
    pc_id = uuid4()
    post_id = uuid4()
    channel = _channel()

    post = type(
        "FakePost",
        (),
        {"id": post_id, "content": {"twitter": {"text": "hello world"}}},
    )
    post_channel = type("FakePC", (), {"id": pc_id, "post_id": post_id, "channel_id": channel.id})
    media_assets: list[object] = []

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        route = router.post(TWEETS_URL).respond(201, json={"data": {"id": "999"}})

        gateway = TwitterGateway(
            session=AsyncMock(), http_client=client, rate_limiter=_always_allow_limiter()
        )
        # Skip the DB lookup — inject loader return directly.
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, media_assets, post_channel)
        )

        result = await gateway.publish_post_channel(pc_id)

        assert isinstance(result, PublishResult)
        assert result.success is True
        assert result.platform_post_id == "999"
        assert result.platform_url is not None
        assert "999" in result.platform_url
        body = route.calls.last.request.content.decode()
        assert "hello world" in body
        # Auth header must be set.
        auth = route.calls.last.request.headers["authorization"]
        assert auth == f"Bearer {channel.access_token}"


@pytest.mark.asyncio
async def test_publish_with_media_uploads_first_then_attaches_media_ids() -> None:
    """Media flow: v1.1 upload returns media_id_string; v2 tweet receives media.media_ids."""
    pc_id = uuid4()
    post_id = uuid4()
    channel = _channel()

    media = type(
        "FakeMedia",
        (),
        {
            "id": uuid4(),
            "cdn_url": "https://cdn/example.png",
            "mime_type": "image/png",
        },
    )
    post = type(
        "FakePost",
        (),
        {"id": post_id, "content": {"twitter": {"text": "with image"}}},
    )
    post_channel = type("FakePC", (), {"id": pc_id, "post_id": post_id, "channel_id": channel.id})

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.get("https://cdn/example.png").respond(200, content=b"PNGDATA")
        router.post(MEDIA_UPLOAD_URL).respond(200, json={"media_id_string": "MED1", "media_id": 1})
        tweet_route = router.post(TWEETS_URL).respond(201, json={"data": {"id": "T1"}})

        gateway = TwitterGateway(
            session=AsyncMock(), http_client=client, rate_limiter=_always_allow_limiter()
        )
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [media], post_channel)
        )

        result = await gateway.publish_post_channel(pc_id)
        assert result.success is True
        body = tweet_route.calls.last.request.content.decode()
        assert '"media_ids":["MED1"]' in body or '"media_ids": ["MED1"]' in body


@pytest.mark.asyncio
async def test_publish_threading_passes_reply_in_reply_to_tweet_id() -> None:
    """``content['twitter']['reply_to_tweet_id']`` becomes ``reply.in_reply_to_tweet_id``."""
    pc_id = uuid4()
    post_id = uuid4()
    channel = _channel()

    post = type(
        "FakePost",
        (),
        {
            "id": post_id,
            "content": {
                "twitter": {
                    "text": "second tweet",
                    "reply_to_tweet_id": "9999",
                }
            },
        },
    )
    post_channel = type("FakePC", (), {"id": pc_id, "post_id": post_id, "channel_id": channel.id})

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        route = router.post(TWEETS_URL).respond(201, json={"data": {"id": "T2"}})

        gateway = TwitterGateway(
            session=AsyncMock(), http_client=client, rate_limiter=_always_allow_limiter()
        )
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [], post_channel)
        )
        await gateway.publish_post_channel(pc_id)

        body = route.calls.last.request.content.decode()
        assert '"in_reply_to_tweet_id":"9999"' in body or '"in_reply_to_tweet_id": "9999"' in body


@pytest.mark.asyncio
async def test_publish_429_returns_retry_after() -> None:
    """A 429 response is translated to ``PublishResult.retry_after``."""
    pc_id = uuid4()
    post_id = uuid4()
    channel = _channel()

    post = type(
        "FakePost",
        (),
        {"id": post_id, "content": {"twitter": {"text": "spammy"}}},
    )
    post_channel = type("FakePC", (), {"id": pc_id, "post_id": post_id, "channel_id": channel.id})

    reset_epoch = int(time.time()) + 137

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TWEETS_URL).respond(
            429,
            json={"title": "Too Many Requests"},
            headers={"x-rate-limit-reset": str(reset_epoch)},
        )

        gateway = TwitterGateway(
            session=AsyncMock(), http_client=client, rate_limiter=_always_allow_limiter()
        )
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [], post_channel)
        )
        result = await gateway.publish_post_channel(pc_id)

        assert result.success is False
        assert result.retry_after is not None
        assert 100 < result.retry_after <= 138


@pytest.mark.asyncio
async def test_publish_skips_network_when_local_rate_limit_exhausted() -> None:
    """If the local limiter rejects, we must not hit the Twitter API."""
    pc_id = uuid4()
    post_id = uuid4()
    channel = _channel()

    post = type(
        "FakePost",
        (),
        {"id": post_id, "content": {"twitter": {"text": "nope"}}},
    )
    post_channel = type("FakePC", (), {"id": pc_id, "post_id": post_id, "channel_id": channel.id})

    limiter = AsyncMock()
    limiter.check_and_consume = AsyncMock(
        side_effect=RateLimitError("local limit exceeded", retry_after_seconds=42)
    )

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        tweet_route = router.post(TWEETS_URL).respond(200, json={"data": {"id": "X"}})
        gateway = TwitterGateway(session=AsyncMock(), http_client=client, rate_limiter=limiter)
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [], post_channel)
        )
        result = await gateway.publish_post_channel(pc_id)

        assert result.success is False
        assert result.retry_after == 42
        assert tweet_route.called is False


@pytest.mark.asyncio
async def test_publish_uses_basic_tier_limit_when_set() -> None:
    """`twitter_tier='basic'` raises the limit to 100/day."""
    pc_id = uuid4()
    channel = _channel(twitter_tier="basic")
    post = type(
        "FakePost",
        (),
        {"id": uuid4(), "content": {"twitter": {"text": "hi"}}},
    )
    post_channel = type("FakePC", (), {"id": pc_id})

    limiter = _always_allow_limiter()

    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        router.post(TWEETS_URL).respond(201, json={"data": {"id": "OK"}})
        gateway = TwitterGateway(session=AsyncMock(), http_client=client, rate_limiter=limiter)
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [], post_channel)
        )
        await gateway.publish_post_channel(pc_id)

        limiter.check_and_consume.assert_awaited_once()
        call_kwargs = limiter.check_and_consume.await_args.kwargs
        assert call_kwargs["limit"] == 100
        assert call_kwargs["window_seconds"] == 86_400
        assert call_kwargs["platform"] == "twitter"
        assert call_kwargs["key"] == f"rl:twitter:{channel.id}"


@pytest.mark.asyncio
async def test_publish_returns_failure_when_no_content_variant() -> None:
    """A post with no Twitter variant must produce a structured failure."""
    pc_id = uuid4()
    channel = _channel()
    post = type("FakePost", (), {"id": uuid4(), "content": {}})
    post_channel = type("FakePC", (), {"id": pc_id})

    async with httpx.AsyncClient() as client:
        gateway = TwitterGateway(
            session=AsyncMock(), http_client=client, rate_limiter=_always_allow_limiter()
        )
        gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
            return_value=(post, channel, [], post_channel)
        )
        result = await gateway.publish_post_channel(pc_id)
        assert result.success is False
        assert result.error is not None
        assert "twitter" in result.error.lower()
