"""Thin async HTTP client for the Post for Me API — Layer 3 (ADR-016).

Post for Me (https://www.postforme.dev) exposes one REST API over many social
platforms. A Quickstart project uses Post for Me's own approved platform
apps, so connecting Instagram / Facebook / TikTok needs no app review on our
side. One server-side Bearer API key authenticates every call; it is read
from ``core.config.settings`` and is never logged.

API reference: ``docs/vendor/postforme-openapi.yaml``.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.config import settings
from core.telemetry import get_logger

logger = get_logger(__name__)


class PostForMeError(Exception):
    """A Post for Me API call failed (HTTP error, transport, misconfiguration).

    Attributes:
        message: Human-readable reason (provider message when available).
        status: HTTP status when Post for Me answered, else ``None``.
        code: Local error code (``not_configured``) when applicable.
        retry_after: Seconds from the ``Retry-After`` header, when present.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        retry_after: int | None = None,
    ) -> None:
        """Store the mapped error detail."""
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.retry_after = retry_after


def _parse_retry_after(response: httpx.Response) -> int | None:
    """Return integer ``Retry-After`` seconds if the header parses as one."""
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0, int(raw))
    except ValueError:
        return None


def _error_message(payload: Any, status_code: int) -> str:
    """Extract a readable message from a Post for Me error body.

    Validation errors come back as ``{"error": ["...", "..."]}``; other
    failures as ``{"message": "..."}`` or ``{"error": "..."}``.
    """
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, list) and err:
            return "; ".join(str(e) for e in err)
        if isinstance(err, str) and err:
            return err
        msg = payload.get("message")
        if isinstance(msg, list) and msg:
            return "; ".join(str(m) for m in msg)
        if isinstance(msg, str) and msg:
            return msg
    return f"Post for Me returned HTTP {status_code}"


class PostForMeClient:
    """Minimal JSON client for ``api.postforme.dev``.

    Args:
        http_client: Shared request-scoped client (injected by dispatchers).
            A fresh client is created per call when not supplied.
        api_key: Override for tests; defaults to ``settings.postforme_api_key``.
        base_url: Override for tests; defaults to ``settings.postforme_base_url``.
    """

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        """Bind the client to an optional shared transport + credentials."""
        self._http = http_client
        self._api_key = api_key
        self._base_url = base_url

    def _resolve_api_key(self) -> str:
        """Return the configured API key or raise a not-configured error."""
        key = self._api_key
        if key is None:
            key = settings.postforme_api_key.get_secret_value()
        if not key:
            raise PostForMeError(
                "Post for Me API key is not configured (set POSTFORME_API_KEY)",
                code="not_configured",
            )
        return key

    def _resolve_base_url(self) -> str:
        """Return the API base URL (no trailing slash)."""
        return (self._base_url or settings.postforme_base_url).rstrip("/")

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform one call and return the decoded JSON object.

        List values in ``params`` are sent as repeated keys
        (``?platform=x&platform=facebook``), which is how Post for Me filters.

        Raises:
            PostForMeError: On transport failure or HTTP >= 400.
        """
        url = f"{self._resolve_base_url()}{path}"
        headers = {"Authorization": f"Bearer {self._resolve_api_key()}"}

        async def _send(client: httpx.AsyncClient) -> httpx.Response:
            """Dispatch one request through ``client``."""
            return await client.request(method, url, params=params, json=json, headers=headers)

        try:
            if self._http is not None:
                response = await _send(self._http)
            else:
                async with httpx.AsyncClient(timeout=30) as client:
                    response = await _send(client)
        except httpx.HTTPError as exc:
            logger.warning("postforme.transport_error", method=method, path=path, error=str(exc))
            raise PostForMeError(f"Post for Me request failed: {exc}") from exc

        try:
            payload: Any = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400:
            raise PostForMeError(
                _error_message(payload, response.status_code),
                status=response.status_code,
                retry_after=_parse_retry_after(response),
            )
        if not isinstance(payload, dict):
            return {"data": payload}
        return payload
