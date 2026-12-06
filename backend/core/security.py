"""Cryptographic helpers — Fernet token encryption, password hashing, JWT.

ADR-003 (JWT/RS256), ADR §3.2 (token encryption at rest).
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

import jwt
from cryptography.fernet import Fernet, InvalidToken
from passlib.context import CryptContext

from core.config import settings

# ---- Password hashing --------------------------------------------------------

_pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plaintext: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return _pwd_ctx.hash(plaintext)


def verify_password(plaintext: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    return _pwd_ctx.verify(plaintext, hashed)


# ---- Fernet encryption (OAuth tokens at rest) --------------------------------


class TokenEncryption:
    """Encrypt/decrypt OAuth tokens with Fernet.

    Key is sourced from ENCRYPTION_KEY (urlsafe-base64 32-byte Fernet key).
    """

    def __init__(self, key: str | bytes) -> None:
        if not key:
            raise ValueError(
                "ENCRYPTION_KEY is required. Generate one with "
                "`python -c 'from cryptography.fernet import Fernet; "
                "print(Fernet.generate_key().decode())'`"
            )
        if isinstance(key, str):
            key = key.encode("ascii")
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a string, returning a urlsafe-base64 string."""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a Fernet ciphertext string. Raises InvalidToken if tampered."""
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Encrypted token is corrupt or wrong key") from exc


_encryption: TokenEncryption | None = None


def get_token_encryption() -> TokenEncryption:
    """Return the singleton TokenEncryption instance."""
    global _encryption
    if _encryption is None:
        key = settings.encryption_key.get_secret_value()
        _encryption = TokenEncryption(key)
    return _encryption


# ---- JWT (RS256) -------------------------------------------------------------

TokenType = Literal["access", "refresh"]


def _load_pem(b64: str) -> bytes:
    """Decode a base64-encoded PEM key."""
    if not b64:
        raise ValueError("JWT key not configured")
    return base64.b64decode(b64.encode("ascii"))


def _now_utc() -> datetime:
    return datetime.now(UTC)


def create_token(
    subject: str,
    token_type: TokenType,
    *,
    workspace_id: str | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Issue a signed RS256 JWT for the given subject.

    Args:
        subject: Stable user identifier (uuid string).
        token_type: "access" (short-lived) or "refresh" (long-lived).
        workspace_id: Optional active workspace context.
        extra_claims: Additional non-sensitive claims to embed.

    Returns:
        Encoded JWT string.
    """
    now = _now_utc()
    if token_type == "access":
        expires_at = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    else:
        expires_at = now + timedelta(days=settings.jwt_refresh_token_expire_days)

    claims: dict[str, Any] = {
        "sub": subject,
        "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid4()),
        "type": token_type,
    }
    if workspace_id:
        claims["workspace_id"] = workspace_id
    if extra_claims:
        claims.update(extra_claims)

    private_key = _load_pem(settings.jwt_private_key.get_secret_value())
    return jwt.encode(claims, private_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    """Verify and decode a JWT. Raises jwt.InvalidTokenError if invalid/expired."""
    public_key = _load_pem(settings.jwt_public_key.get_secret_value())
    return jwt.decode(
        token,
        public_key,
        algorithms=[settings.jwt_algorithm],
        issuer=settings.jwt_issuer,
    )
