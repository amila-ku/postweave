"""RefreshToken domain entity — Layer 1."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID


@dataclass
class RefreshToken:
    """A persisted refresh token record.

    Per ADR-003 we store **only** a sha256 hash of the raw token — never the
    plaintext value. ``token_hash`` is the hex digest the repository writes
    to / looks up from the DB.

    Attributes:
        id: Row primary key.
        user_id: User the token authenticates.
        token_hash: sha256 hex digest of the raw refresh token.
        expires_at: Absolute UTC expiry timestamp.
        revoked_at: When the token was revoked (``None`` while active).
        created_at: When the row was inserted.
    """

    id: UUID
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked_at: datetime | None = None
    created_at: datetime | None = None

    def is_active(self, *, now: datetime | None = None) -> bool:
        """Return ``True`` if the token is neither revoked nor expired.

        Args:
            now: Override the reference time (defaults to ``datetime.now(UTC)``).
        """
        reference = now or datetime.now(UTC)
        return self.revoked_at is None and self.expires_at > reference

    def revoke(self, *, now: datetime | None = None) -> None:
        """Mark the token revoked. Idempotent."""
        if self.revoked_at is None:
            self.revoked_at = now or datetime.now(UTC)
