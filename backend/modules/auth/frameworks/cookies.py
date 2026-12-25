"""Refresh-token cookie helpers — Layer 4 (ADR-017).

The refresh token is set as an ``HttpOnly`` cookie so page JavaScript (and
therefore XSS) can never read it. It is scoped to the auth endpoints and
``SameSite=Strict``, so the browser only sends it on same-site requests to
``/api/v1/auth/*``.

Every endpoint that reads or sets the cookie (signup, login, refresh, logout)
also requires ``Content-Type: application/json``. A page on another origin
can't send that header without a CORS preflight, which the origin allowlist
refuses. That backs up ``SameSite`` as the CSRF defence, and covers what
``SameSite`` doesn't: a hostile *same-site* origin (another subdomain) posting
a body with no Content-Type, which FastAPI would otherwise parse as JSON, to
log the victim into an attacker's account (login CSRF).
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Request, Response

from core.config import settings
from core.exceptions import DomainError

REFRESH_COOKIE_PATH = "/api/v1/auth"


class JsonRequestRequiredError(DomainError):
    """Raised when a cookie-authenticated endpoint is called without a JSON body."""

    status_code = 415
    error_type = "https://postweave.dev/errors/json-required"
    title = "JSON request required"


def require_json_request(request: Request) -> None:
    """FastAPI dependency: reject requests whose body isn't ``application/json``."""
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise JsonRequestRequiredError("Send a JSON body (Content-Type: application/json)")


def read_refresh_cookie(request: Request) -> str | None:
    """Return the raw refresh token from the request cookie, if any."""
    value = request.cookies.get(settings.auth_cookie_name)
    return value or None


def set_refresh_cookie(response: Response, raw_token: str, expires_at: datetime) -> None:
    """Attach the refresh token to ``response`` as an HttpOnly cookie."""
    max_age = max(0, int((expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_token,
        max_age=max_age,
        expires=expires_at,
        path=REFRESH_COOKIE_PATH,
        domain=settings.auth_cookie_domain,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def clear_refresh_cookie(response: Response) -> None:
    """Expire the refresh cookie (attributes must match the ones it was set with)."""
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path=REFRESH_COOKIE_PATH,
        domain=settings.auth_cookie_domain,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )
