"""HTTP behaviour of the refresh-token cookie (ADR-017).

Use cases are stubbed; these tests pin down what goes over the wire: the
refresh token only ever travels in an HttpOnly cookie, never in a body.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.config import settings
from modules.auth.entities.exceptions import RefreshTokenRevokedError
from modules.auth.entities.user import User
from modules.auth.frameworks.dependencies import (
    get_login_use_case,
    get_logout_use_case,
    get_refresh_tokens_use_case,
    get_sign_up_use_case,
)
from modules.auth.use_cases.login import LoginOutput
from modules.auth.use_cases.logout import LogoutOutput
from modules.auth.use_cases.ports import IssuedTokens
from modules.auth.use_cases.refresh_tokens import RefreshTokensOutput
from modules.auth.use_cases.sign_up import SignUpOutput

COOKIE = settings.auth_cookie_name
WS = uuid4()


def _tokens(refresh: str = "raw-refresh-1") -> IssuedTokens:
    return IssuedTokens(
        access_token="access.jwt",
        refresh_token=refresh,
        refresh_token_expires_at=datetime.now(UTC) + timedelta(days=7),
    )


def _user() -> User:
    return User(
        id=uuid4(),
        email="kim@example.com",
        password_hash="x",
        full_name="Kim",
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def stubs() -> dict[str, AsyncMock]:
    user = _user()
    login = AsyncMock()
    login.execute.return_value = LoginOutput(user=user, tokens=_tokens(), workspace_id=WS)
    signup = AsyncMock()
    signup.execute.return_value = SignUpOutput(user=user, workspace_id=WS, tokens=_tokens())
    refresh = AsyncMock()
    refresh.execute.return_value = RefreshTokensOutput(
        user_id=user.id, tokens=_tokens("raw-refresh-2"), workspace_id=WS
    )
    logout = AsyncMock()
    logout.execute.return_value = LogoutOutput(revoked=True)
    return {"login": login, "signup": signup, "refresh": refresh, "logout": logout}


@pytest.fixture
def client(stubs: dict[str, AsyncMock]) -> Iterator[TestClient]:
    import main

    app = main.create_app() if hasattr(main, "create_app") else main.app
    app.dependency_overrides[get_login_use_case] = lambda: stubs["login"]
    app.dependency_overrides[get_sign_up_use_case] = lambda: stubs["signup"]
    app.dependency_overrides[get_refresh_tokens_use_case] = lambda: stubs["refresh"]
    app.dependency_overrides[get_logout_use_case] = lambda: stubs["logout"]
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _set_cookie_header(resp) -> str:  # type: ignore[no-untyped-def]
    headers = [v for k, v in resp.headers.multi_items() if k.lower() == "set-cookie"]
    assert len(headers) == 1, headers
    return headers[0]


def _assert_refresh_cookie(header: str, value: str) -> None:
    lowered = header.lower()
    assert header.startswith(f"{COOKIE}={value};")
    assert "httponly" in lowered
    assert "samesite=strict" in lowered
    assert "path=/api/v1/auth" in lowered
    assert "max-age=" in lowered


# ---- login / signup ---------------------------------------------------------


def test_login_sets_httponly_cookie_and_keeps_refresh_token_out_of_body(
    client: TestClient,
) -> None:
    resp = client.post("/api/v1/auth/login", json={"email": "kim@example.com", "password": "pw"})

    assert resp.status_code == 200
    _assert_refresh_cookie(_set_cookie_header(resp), "raw-refresh-1")
    body = resp.json()["data"]
    assert body["tokens"]["access_token"] == "access.jwt"
    assert "refresh_token" not in body["tokens"]
    assert "raw-refresh-1" not in resp.text


def test_signup_sets_httponly_cookie(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/signup", json={"email": "kim@example.com", "password": "password123"}
    )

    assert resp.status_code == 201
    _assert_refresh_cookie(_set_cookie_header(resp), "raw-refresh-1")
    assert "raw-refresh-1" not in resp.text


def test_cookie_is_not_secure_in_local_but_secure_elsewhere(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"email": "kim@example.com", "password": "pw"}
    monkeypatch.setattr(settings, "environment", "local")
    assert "secure" not in _set_cookie_header(client.post("/api/v1/auth/login", json=body)).lower()

    monkeypatch.setattr(settings, "environment", "production")
    assert "secure" in _set_cookie_header(client.post("/api/v1/auth/login", json=body)).lower()


# ---- refresh ----------------------------------------------------------------


def test_refresh_reads_cookie_and_rotates_it(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    client.cookies.set(COOKIE, "raw-refresh-1", path="/api/v1/auth")

    resp = client.post("/api/v1/auth/refresh", json={})

    assert resp.status_code == 200
    assert stubs["refresh"].execute.await_args.args[0].refresh_token == "raw-refresh-1"
    _assert_refresh_cookie(_set_cookie_header(resp), "raw-refresh-2")
    assert resp.json()["data"]["access_token"] == "access.jwt"
    assert "raw-refresh-2" not in resp.text


def test_refresh_passes_requested_workspace(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    client.cookies.set(COOKIE, "raw-refresh-1", path="/api/v1/auth")
    other = uuid4()

    client.post("/api/v1/auth/refresh", json={"workspace_id": str(other)})

    assert stubs["refresh"].execute.await_args.args[0].workspace_id == other


def test_refresh_without_cookie_is_401(client: TestClient, stubs: dict[str, AsyncMock]) -> None:
    resp = client.post("/api/v1/auth/refresh", json={})

    assert resp.status_code == 401
    stubs["refresh"].execute.assert_not_awaited()


def test_refresh_ignores_a_refresh_token_sent_in_the_body(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    """The old body-based contract is gone; a body token alone doesn't authenticate."""
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": "raw-refresh-1"})

    assert resp.status_code == 401
    stubs["refresh"].execute.assert_not_awaited()


def test_refresh_rejects_non_json_requests(client: TestClient, stubs: dict[str, AsyncMock]) -> None:
    """CSRF backstop: a cross-site form post can't use application/json."""
    client.cookies.set(COOKIE, "raw-refresh-1", path="/api/v1/auth")

    resp = client.post(
        "/api/v1/auth/refresh",
        content="workspace_id=x",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    assert resp.status_code == 415
    stubs["refresh"].execute.assert_not_awaited()


def test_refresh_with_revoked_cookie_is_401(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    stubs["refresh"].execute.side_effect = RefreshTokenRevokedError("revoked")
    client.cookies.set(COOKIE, "stale", path="/api/v1/auth")

    resp = client.post("/api/v1/auth/refresh", json={})

    assert resp.status_code == 401


# ---- logout -----------------------------------------------------------------


def test_logout_revokes_cookie_token_and_clears_cookie_without_access_token(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    client.cookies.set(COOKIE, "raw-refresh-1", path="/api/v1/auth")

    resp = client.post("/api/v1/auth/logout", json={})  # note: no Authorization header

    assert resp.status_code == 204
    assert stubs["logout"].execute.await_args.args[0].refresh_token == "raw-refresh-1"
    header = _set_cookie_header(resp).lower()
    assert header.startswith(f"{COOKIE}=")
    assert "max-age=0" in header
    assert "path=/api/v1/auth" in header


def test_logout_without_cookie_still_succeeds(
    client: TestClient, stubs: dict[str, AsyncMock]
) -> None:
    resp = client.post("/api/v1/auth/logout", json={})

    assert resp.status_code == 204
    stubs["logout"].execute.assert_not_awaited()


def test_logout_rejects_non_json_requests(client: TestClient) -> None:
    client.cookies.set(COOKIE, "raw-refresh-1", path="/api/v1/auth")

    resp = client.post("/api/v1/auth/logout")

    assert resp.status_code == 415


@pytest.mark.parametrize("path", ["/api/v1/auth/login", "/api/v1/auth/signup"])
@pytest.mark.parametrize(
    "headers",
    [
        {},  # no Content-Type: FastAPI would parse the body as JSON
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/x-www-form-urlencoded"},
    ],
    ids=["no-content-type", "text-plain", "form"],
)
def test_session_creating_routes_reject_non_json(
    client: TestClient, stubs: dict[str, AsyncMock], path: str, headers: dict[str, str]
) -> None:
    """Login CSRF backstop: no cookie is set from a request a foreign page could send."""
    body = b'{"email": "attacker@example.com", "password": "password123"}'

    resp = client.post(path, content=body, headers=headers)

    assert resp.status_code == 415
    assert "set-cookie" not in {k.lower() for k in resp.headers}
    stubs["login"].execute.assert_not_awaited()
    stubs["signup"].execute.assert_not_awaited()
