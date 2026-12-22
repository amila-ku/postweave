"""Auth domain exceptions — Layer 1.

All subclass ``core.exceptions.DomainError`` so the global FastAPI handler
maps them to RFC 9457 ProblemDetail responses.
"""

from __future__ import annotations

from core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
)


class UserNotFoundError(NotFoundError):
    """Raised when a user lookup fails."""

    error_type = "https://postweave.dev/errors/user-not-found"
    title = "User not found"


class EmailAlreadyRegisteredError(ConflictError):
    """Raised on sign-up when the email is already taken."""

    error_type = "https://postweave.dev/errors/email-already-registered"
    title = "Email already registered"


class InvalidCredentialsError(AuthenticationError):
    """Raised on login when email or password do not match."""

    error_type = "https://postweave.dev/errors/invalid-credentials"
    title = "Invalid credentials"


class RefreshTokenRevokedError(AuthenticationError):
    """Raised when the supplied refresh token is unknown or revoked."""

    error_type = "https://postweave.dev/errors/refresh-token-revoked"
    title = "Refresh token revoked"


class RefreshTokenExpiredError(AuthenticationError):
    """Raised when the supplied refresh token is past its expiry timestamp."""

    error_type = "https://postweave.dev/errors/refresh-token-expired"
    title = "Refresh token expired"


class WorkspaceAccessDeniedError(AuthorizationError):
    """Raised when a user asks for a token scoped to a workspace they don't belong to."""

    error_type = "https://postweave.dev/errors/workspace-access-denied"
    title = "Workspace access denied"
