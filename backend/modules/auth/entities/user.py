"""User domain entity — Layer 1.

Pure Python; no imports from layers 2, 3, or 4.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass
class User:
    """A platform end-user.

    The ``password_hash`` field carries an already-hashed credential — the
    domain layer never sees plaintext. Soft-delete columns implement ADR-009.

    Attributes:
        id: Time-ordered UUID primary key.
        email: Lower-cased email address (uniqueness enforced at DB layer).
        password_hash: bcrypt hash of the user's password.
        full_name: Optional display name.
        email_verified_at: When the email was verified (``None`` if pending).
        created_at: Row creation timestamp (UTC).
        deleted_at: Soft-delete marker.
    """

    id: UUID
    email: str
    password_hash: str
    full_name: str | None = None
    email_verified_at: datetime | None = None
    created_at: datetime | None = None
    deleted_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        """Return ``True`` if the user has not been soft-deleted."""
        return self.deleted_at is None
