"""Unit tests for :class:`PostForMeGateway` (ADR-016).

httpx is stubbed with :class:`httpx.MockTransport` — no network, no DB. The
publish-context loader is replaced with an AsyncMock returning namespace
rows, matching the Twitter gateway test pattern.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from core.config import settings
from core.exceptions import UpstreamError
from modules.channels.postforme.interface_adapters.postforme_gateway import (
    PostForMeGateway,
    workspace_external_id,
)
from modules.channels.shared.entities.channel import Channel
from modules.channels.shared.entities.exceptions import (
    OAuthCallbackError,
    TokenRefreshFailedError,
)


class _Router:
    """Scripted MockTransport handler: pops queued responses per route."""

    def __init__(self) -> None:
        """Initialise an empty route table + request log."""
        self.routes: dict[tuple[str, str], list[httpx.Response]] = {}
        self.requests: list[httpx.Request] = []

    def add(self, method: str, path: str, response: httpx.Response) -> None:
        """Queue ``response`` for ``method path``."""
        self.routes.setdefault((method, path), []).append(response)

    def handler(self, request: httpx.Request) -> httpx.Response:
        """Record the request and return the next queued response."""
        self.requests.append(request)
        queue = self.routes.get((request.method, request.url.path)) or []
        if not queue:
            return httpx.Response(404, json={"message": "no stub"})
        return queue.pop(0)

    def calls(self, method: str, path: str) -> list[httpx.Request]:
        """Return recorded requests for ``method path``."""
        return [r for r in self.requests if r.method == method and r.url.path == path]


def _gateway(router: _Router, **overrides: Any) -> PostForMeGateway:
    """Build a gateway wired to the stub transport with tiny poll budgets."""
    client = httpx.AsyncClient(transport=httpx.MockTransport(router.handler))
    kwargs: dict[str, Any] = {
        "platform": "instagram",
        "session": AsyncMock(),
        "http_client": client,
        "api_key": "test-key",
        "base_url": "https://pfm.test",
        "poll_timeout_seconds": 3,
        "poll_interval_seconds": 0.0,
    }
    kwargs.update(overrides)
    return PostForMeGateway(**kwargs)


def _channel(**overrides: Any) -> Channel:
    """Build a Post for Me-linked channel entity."""
    kwargs: dict[str, Any] = {
        "id": uuid4(),
        "workspace_id": uuid4(),
        "platform": "instagram",
        "external_account_id": "ig-user-1",
        "access_token": "spc_1",
        "provider": "postforme",
        "provider_account_id": "spc_1",
    }
    kwargs.update(overrides)
    return Channel(**kwargs)


def _with_context(
    gateway: PostForMeGateway,
    *,
    channel: Channel,
    content: dict[str, Any] | None = None,
    media_urls: list[str] | None = None,
    provider_post_id: str | None = None,
) -> SimpleNamespace:
    """Stub the publish-context loader; return the fake post-channel row."""
    post = SimpleNamespace(
        id=uuid4(),
        content=content if content is not None else {"instagram": {"text": "Hello"}},
    )
    media = [
        SimpleNamespace(id=uuid4(), cdn_url=url, r2_key=f"k/{i}.jpg")
        for i, url in enumerate(media_urls or [])
    ]
    pc_orm = SimpleNamespace(provider_post_id=provider_post_id)
    gateway._load_publish_context = AsyncMock(  # type: ignore[method-assign]
        return_value=(post, channel, media, pc_orm)
    )
    return pc_orm


def _json(req: httpx.Request) -> dict[str, Any]:
    """Decode a recorded request body."""
    return json.loads(req.content.decode())


# ---- Connect ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_url_tags_workspace_and_sets_instagram_connection_type() -> None:
    """auth-url carries external_id = workspace tag and Instagram platform_data."""
    router = _Router()
    router.add(
        "POST", "/v1/social-accounts/auth-url", httpx.Response(200, json={"url": "https://auth"})
    )
    gateway = _gateway(router)
    ws = str(uuid4())

    url = await gateway.build_authorize_url(state="s", code_verifier=None, tenant_id=ws)

    assert url == "https://auth"
    req = router.calls("POST", "/v1/social-accounts/auth-url")[0]
    assert req.headers["Authorization"] == "Bearer test-key"
    body = _json(req)
    assert body["platform"] == "instagram"
    assert body["external_id"] == workspace_external_id(ws)
    assert body["permissions"] == ["posts", "feeds"]
    assert body["platform_data"] == {"instagram": {"connection_type": "instagram"}}
    assert "redirect_url_override" not in body  # Quickstart default


@pytest.mark.asyncio
async def test_auth_url_maps_twitter_to_x_and_applies_redirect_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Our ``twitter`` is Post for Me ``x``; an override URL is formatted per platform."""
    monkeypatch.setattr(
        settings, "postforme_redirect_url_override", "https://app/channels/{platform}/return"
    )
    router = _Router()
    router.add(
        "POST", "/v1/social-accounts/auth-url", httpx.Response(200, json={"url": "https://x"})
    )
    gateway = _gateway(router, platform="twitter")

    await gateway.build_authorize_url(state="s", code_verifier="v", tenant_id="ws-1")

    body = _json(router.calls("POST", "/v1/social-accounts/auth-url")[0])
    assert body["platform"] == "x"
    assert body["platform_data"] == {"x": {"connection_type": "oauth2"}}
    assert body["redirect_url_override"] == "https://app/channels/twitter/return"


@pytest.mark.asyncio
async def test_auth_url_requires_workspace() -> None:
    """No tenant -> refuse rather than create an untagged account."""
    gateway = _gateway(_Router())
    with pytest.raises(OAuthCallbackError):
        await gateway.build_authorize_url(state="s", code_verifier=None, tenant_id=None)


@pytest.mark.asyncio
async def test_missing_api_key_is_a_clear_error() -> None:
    """Empty key -> OAuthCallbackError mentioning POSTFORME_API_KEY, no HTTP call."""
    router = _Router()
    gateway = _gateway(router, api_key="")
    with pytest.raises(OAuthCallbackError, match="POSTFORME_API_KEY"):
        await gateway.build_authorize_url(state="s", code_verifier=None, tenant_id="ws")
    assert router.requests == []


# ---- Accounts ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_accounts_filters_by_workspace_and_drops_foreign_rows() -> None:
    """Server filter is requested AND re-checked; tokens are never mapped."""
    ws = "ws-1"
    tag = workspace_external_id(ws)
    router = _Router()
    router.add(
        "GET",
        "/v1/social-accounts",
        httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "spc_1",
                        "platform": "instagram",
                        "username": "creator",
                        "user_id": "1784",
                        "profile_photo_url": "https://cdn/p.jpg",
                        "status": "connected",
                        "external_id": tag,
                        "access_token": "SECRET",
                        "metadata": {"display_name": "Creator"},
                    },
                    {"id": "spc_2", "status": "connected", "external_id": "postweave-ws:other"},
                    {"id": "spc_3", "user_id": "99", "status": "disconnected", "external_id": tag},
                ],
                "meta": {"total": 3, "offset": 0, "limit": 100, "next": None},
            },
        ),
    )
    gateway = _gateway(router)

    accounts = await gateway.list_accounts(tenant_id=ws, network="instagram")

    assert [a.id for a in accounts] == ["spc_1", "spc_3"]
    first = accounts[0]
    assert first.network_unique_id == "1784"
    assert first.nickname == "Creator"
    assert first.is_active is True
    assert accounts[1].is_active is False
    req = router.calls("GET", "/v1/social-accounts")[0]
    assert req.url.params.get_list("platform") == ["instagram"]
    assert req.url.params.get_list("external_id") == [tag]


@pytest.mark.asyncio
async def test_check_health_and_refresh() -> None:
    """connected -> healthy; disconnected -> refresh raises TokenRefreshFailedError."""
    router = _Router()
    router.add(
        "GET", "/v1/social-accounts/spc_1", httpx.Response(200, json={"status": "connected"})
    )
    router.add(
        "GET", "/v1/social-accounts/spc_1", httpx.Response(200, json={"status": "disconnected"})
    )
    gateway = _gateway(router)

    tokens = await gateway.refresh("spc_1")
    assert tokens.access_token == "spc_1"
    assert tokens.expires_at is None
    with pytest.raises(TokenRefreshFailedError):
        await gateway.refresh("spc_1")


@pytest.mark.asyncio
async def test_check_health_raises_on_transient_error() -> None:
    """A 5xx is not mistaken for a lost account."""
    router = _Router()
    router.add("GET", "/v1/social-accounts/spc_1", httpx.Response(503, json={"message": "down"}))
    with pytest.raises(UpstreamError):
        await _gateway(router).check_health("spc_1")


@pytest.mark.asyncio
async def test_revoke_disconnects_and_swallows_errors() -> None:
    """revoke -> POST disconnect; provider failure does not propagate."""
    router = _Router()
    router.add("POST", "/v1/social-accounts/spc_1/disconnect", httpx.Response(500, json={}))
    await _gateway(router).revoke("spc_1")
    assert len(router.calls("POST", "/v1/social-accounts/spc_1/disconnect")) == 1


# ---- Publish -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_publish_creates_post_persists_id_and_polls_result() -> None:
    """Create (no scheduled_at) -> persist id -> poll until result -> success."""
    router = _Router()
    router.add("GET", "/v1/social-posts", httpx.Response(200, json={"data": [], "meta": {}}))
    router.add("POST", "/v1/social-posts", httpx.Response(200, json={"id": "sp_1"}))
    router.add("GET", "/v1/social-post-results", httpx.Response(200, json={"data": []}))
    router.add(
        "GET",
        "/v1/social-post-results",
        httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "spr_1",
                        "post_id": "sp_1",
                        "social_account_id": "spc_1",
                        "success": True,
                        "error": None,
                        "platform_data": {"id": "17890", "url": "https://instagram.com/p/x"},
                    }
                ]
            },
        ),
    )
    gateway = _gateway(router)
    pc_id = uuid4()
    content = {"instagram": {"text": "Hi", "postforme": {"placement": "reels"}}}
    pc_orm = _with_context(
        gateway, channel=_channel(), content=content, media_urls=["https://cdn/a.mp4"]
    )

    result = await gateway.publish_post_channel(pc_id)

    assert result.success is True
    assert result.platform_post_id == "17890"
    assert result.platform_url == "https://instagram.com/p/x"
    assert result.provider_post_id == "sp_1"
    assert pc_orm.provider_post_id == "sp_1"
    body = _json(router.calls("POST", "/v1/social-posts")[0])
    assert body == {
        "caption": "Hi",
        "social_accounts": ["spc_1"],
        "external_id": str(pc_id),
        "media": [{"url": "https://cdn/a.mp4"}],
        "platform_configurations": {"instagram": {"placement": "reels"}},
    }
    assert "scheduled_at" not in body


@pytest.mark.asyncio
async def test_publish_reuses_post_found_by_external_id() -> None:
    """A crash after create: the retry finds the post by external_id, never re-posts."""
    router = _Router()
    router.add("GET", "/v1/social-posts", httpx.Response(200, json={"data": [{"id": "sp_9"}]}))
    router.add(
        "GET",
        "/v1/social-post-results",
        httpx.Response(
            200,
            json={"data": [{"post_id": "sp_9", "success": True, "platform_data": {"id": "p9"}}]},
        ),
    )
    gateway = _gateway(router)
    pc_orm = _with_context(gateway, channel=_channel())

    result = await gateway.publish_post_channel(uuid4())

    assert result.success is True
    assert router.calls("POST", "/v1/social-posts") == []
    assert pc_orm.provider_post_id == "sp_9"


@pytest.mark.asyncio
async def test_publish_with_persisted_id_skips_lookup_and_create() -> None:
    """A stored provider_post_id goes straight to polling."""
    router = _Router()
    router.add(
        "GET",
        "/v1/social-post-results",
        httpx.Response(
            200, json={"data": [{"success": False, "error": {"message": "Video too long"}}]}
        ),
    )
    gateway = _gateway(router)
    _with_context(gateway, channel=_channel(), provider_post_id="sp_5")

    result = await gateway.publish_post_channel(uuid4())

    assert result.success is False
    assert result.error == "Video too long"
    assert result.retry_after is None
    assert result.provider_post_id == "sp_5"
    assert router.calls("GET", "/v1/social-posts") == []


@pytest.mark.asyncio
async def test_publish_timeout_returns_retry_hint_with_provider_id() -> None:
    """No result inside the budget -> retriable failure carrying the post id."""
    router = _Router()
    for _ in range(10):
        router.add("GET", "/v1/social-post-results", httpx.Response(200, json={"data": []}))
    gateway = _gateway(router, poll_timeout_seconds=2)
    _with_context(gateway, channel=_channel(), provider_post_id="sp_7")

    result = await gateway.publish_post_channel(uuid4())

    assert result.success is False
    assert result.retry_after == 60
    assert result.provider_post_id == "sp_7"


@pytest.mark.asyncio
async def test_publish_maps_rate_limit_and_validation_errors() -> None:
    """429 -> retriable with Retry-After; 400 -> permanent with joined messages."""
    router = _Router()
    router.add("GET", "/v1/social-posts", httpx.Response(200, json={"data": []}))
    router.add(
        "POST",
        "/v1/social-posts",
        httpx.Response(429, headers={"Retry-After": "30"}, json={"message": "slow down"}),
    )
    router.add("GET", "/v1/social-posts", httpx.Response(200, json={"data": []}))
    router.add(
        "POST",
        "/v1/social-posts",
        httpx.Response(400, json={"error": ["caption too long", "bad media"]}),
    )
    gateway = _gateway(router)

    _with_context(gateway, channel=_channel())
    limited = await gateway.publish_post_channel(uuid4())
    _with_context(gateway, channel=_channel())
    invalid = await gateway.publish_post_channel(uuid4())

    assert (limited.success, limited.retry_after, limited.error) == (False, 30, "slow down")
    assert (invalid.retry_after, invalid.error) == (None, "caption too long; bad media")


@pytest.mark.asyncio
async def test_publish_rejects_non_https_media_and_unlinked_channel() -> None:
    """Media must be public HTTPS; a direct channel can't publish via Post for Me."""
    gateway = _gateway(_Router())
    _with_context(gateway, channel=_channel(), media_urls=["http://insecure/a.jpg"])
    insecure = await gateway.publish_post_channel(uuid4())
    _with_context(gateway, channel=_channel(provider="direct", provider_account_id=None))
    unlinked = await gateway.publish_post_channel(uuid4())

    assert insecure.success is False and "HTTPS" in (insecure.error or "")
    assert unlinked.success is False and "reconnect" in (unlinked.error or "")
