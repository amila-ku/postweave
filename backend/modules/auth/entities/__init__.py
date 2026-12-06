"""Auth domain entities — Layer 1 (no outward dependencies)."""

from .exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    RefreshTokenExpiredError,
    RefreshTokenRevokedError,
    UserNotFoundError,
)
from .refresh_token import RefreshToken
from .user import User

__all__ = [
    "EmailAlreadyRegisteredError",
    "InvalidCredentialsError",
    "RefreshToken",
    "RefreshTokenExpiredError",
    "RefreshTokenRevokedError",
    "User",
    "UserNotFoundError",
]
