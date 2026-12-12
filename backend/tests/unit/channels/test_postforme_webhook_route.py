"""HTTP-level tests for ``POST /api/v1/channels/postforme/webhook`` (ADR-016).

The reconciler dependency is overridden, so no DB is touched; these tests
pin the fail-closed secret check and the event dispatch.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from core.config import settings
from modules.channels.shared.frameworks.dependencies import (
    get_reconcile_provider_event_use_case,
)
from modules.channels.shared.use_cases.reconcile_provider_event import ReconcileOutput

URL = "/api/v1/channels/postforme/webhook"
RESULT_EVENT: dict[str, Any] = {
    "event_type": "social.post.result.created",
    "data": {"post_id": "sp_1", "social_account_id": "spc_1", "success": True, "platform_data": {}},
}


@pytest.fixture
def reconciler() -> AsyncMock:
    """A reconciler double returning a handled outcome."""
    mock = AsyncMock()
    mock.apply_post_result.return_value = ReconcileOutput(handled=True, reason="marked published")
    return mock


@pytest.fixture
def client(reconciler: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """App client with the reconciler overridden and a known webhook secret."""
    import main

    app = main.create_app() if hasattr(main, "create_app") else main.app
    app.dependency_overrides[get_reconcile_provider_event_use_case] = lambda: reconciler
    monkeypatch.setattr(settings, "postforme_webhook_secret", SecretStr("whsec"))
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_valid_secret_dispatches_post_result(client: TestClient, reconciler: AsyncMock) -> None:
    """Correct header -> 200 and the translated event reaches the reconciler."""
    resp = client.post(URL, json=RESULT_EVENT, headers={"Post-For-Me-Webhook-Secret": "whsec"})

    assert resp.status_code == 200
    assert resp.json()["handled"] is True
    event = reconciler.apply_post_result.await_args.args[0]
    assert event.provider_post_id == "sp_1"


def test_wrong_or_missing_secret_is_401(client: TestClient, reconciler: AsyncMock) -> None:
    """Bad/missing header -> 401 before any reconciliation."""
    assert (
        client.post(URL, json=RESULT_EVENT, headers={"Post-For-Me-Webhook-Secret": "x"}).status_code
        == 401
    )
    assert client.post(URL, json=RESULT_EVENT).status_code == 401
    reconciler.apply_post_result.assert_not_awaited()


def test_unconfigured_secret_fails_closed(
    client: TestClient, reconciler: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No configured secret -> 503, never accept unauthenticated events."""
    monkeypatch.setattr(settings, "postforme_webhook_secret", SecretStr(""))
    resp = client.post(URL, json=RESULT_EVENT, headers={"Post-For-Me-Webhook-Secret": ""})
    assert resp.status_code == 503
    reconciler.apply_post_result.assert_not_awaited()


def test_ignored_event_still_returns_200(client: TestClient, reconciler: AsyncMock) -> None:
    """Events we don't act on are acknowledged so Post for Me doesn't retry them."""
    resp = client.post(
        URL,
        json={"event_type": "social.post.created", "data": {"id": "sp_1"}},
        headers={"Post-For-Me-Webhook-Secret": "whsec"},
    )
    assert resp.status_code == 200
    assert resp.json()["handled"] is False
