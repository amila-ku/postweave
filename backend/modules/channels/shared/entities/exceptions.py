"""Channel domain exceptions — Layer 1.

Subclass ``core.exceptions.*`` so the global FastAPI handler renders them
as RFC 9457 ProblemDetail responses.
"""

from __future__ import annotations

from core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    DomainError,
    NotFoundError,
    UpstreamError,
    ValidationError,
)

__all__ = [
    "AuthenticationError",
    "AuthorizationError",
    "ChannelIntegrationNotReadyError",
    "ChannelNotFoundError",
    "DomainError",
    "NotFoundError",
    "OAuthCallbackError",
    "OAuthStateInvalidError",
    "TokenRefreshFailedError",
    "UnsupportedPlatformError",
    "UpstreamError",
    "ValidationError",
]


class ChannelNotFoundError(NotFoundError):
    """Raised when a channel lookup returns no rows."""

    error_type = "https://postweave.dev/errors/channel-not-found"
    title = "Channel not found"


class OAuthStateInvalidError(AuthenticationError):
    """Raised when the OAuth ``state`` parameter is unknown, expired, or already consumed."""

    error_type = "https://postweave.dev/errors/oauth-state-invalid"
    title = "OAuth state invalid"


class OAuthCallbackError(UpstreamError):
    """Raised when the OAuth provider's token exchange call fails."""

    error_type = "https://postweave.dev/errors/oauth-callback-failed"
    title = "OAuth callback failed"


class TokenRefreshFailedError(UpstreamError):
    """Raised when refreshing an OAuth token at the provider fails."""

    error_type = "https://postweave.dev/errors/token-refresh-failed"
    title = "Token refresh failed"


class UnsupportedPlatformError(ValidationError):
    """Raised when a platform string isn't one of the four supported values."""

    error_type = "https://postweave.dev/errors/unsupported-platform"
    title = "Unsupported platform"


class ChannelIntegrationNotReadyError(DomainError):
    """Raised by stub gateways for platforms that aren't implemented yet."""

    status_code = 501
    error_type = "https://postweave.dev/errors/integration-not-ready"
    title = "Integration not ready"
