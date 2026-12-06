"""Application-level exception hierarchy + RFC 9457 ProblemDetail mapping.

Domain modules raise their own `DomainError` subclasses; FastAPI exception
handlers (registered in main.py) translate to ProblemDetail responses.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base for all domain-level errors. Maps to RFC 9457 ProblemDetail.

    Subclass and override `status_code`, `error_type`, and `title`.
    """

    status_code: int = 400
    error_type: str = "about:blank"
    title: str = "Domain error"

    def __init__(self, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra

    def to_problem_detail(self) -> dict[str, Any]:
        """Render as RFC 9457 ProblemDetail dict."""
        payload: dict[str, Any] = {
            "type": self.error_type,
            "title": self.title,
            "status": self.status_code,
            "detail": self.detail,
        }
        payload.update(self.extra)
        return payload


# ---- Generic categories used across modules ---------------------------------


class NotFoundError(DomainError):
    """Resource was looked up but does not exist."""

    status_code = 404
    error_type = "https://postweave.dev/errors/not-found"
    title = "Resource not found"


class ConflictError(DomainError):
    """Resource state conflicts with the requested change."""

    status_code = 409
    error_type = "https://postweave.dev/errors/conflict"
    title = "Conflict"


class ValidationError(DomainError):
    """Input failed semantic validation (after Pydantic parsing)."""

    status_code = 422
    error_type = "https://postweave.dev/errors/validation"
    title = "Validation failed"


class AuthenticationError(DomainError):
    """Caller is not authenticated."""

    status_code = 401
    error_type = "https://postweave.dev/errors/authentication"
    title = "Authentication required"


class AuthorizationError(DomainError):
    """Caller is authenticated but lacks permission for the resource."""

    status_code = 403
    error_type = "https://postweave.dev/errors/authorization"
    title = "Forbidden"


class RateLimitError(DomainError):
    """Caller exceeded a rate limit (internal or upstream)."""

    status_code = 429
    error_type = "https://postweave.dev/errors/rate-limit"
    title = "Rate limit exceeded"

    def __init__(self, detail: str, retry_after_seconds: int | None = None) -> None:
        super().__init__(detail, retry_after=retry_after_seconds)
        self.retry_after_seconds = retry_after_seconds


class UpstreamError(DomainError):
    """An external platform API call failed (non-retriable at this layer)."""

    status_code = 502
    error_type = "https://postweave.dev/errors/upstream"
    title = "Upstream service error"
