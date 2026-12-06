"""Bcrypt-backed :class:`PasswordHasherPort` implementation — Layer 3.

Thin wrapper around :func:`core.security.hash_password` /
:func:`core.security.verify_password` so the use cases can inject a
:class:`PasswordHasherPort` without importing the framework helpers directly.
"""

from __future__ import annotations

from core.security import hash_password, verify_password

from ..use_cases.ports import PasswordHasherPort


class BcryptPasswordHasher(PasswordHasherPort):
    """Bcrypt implementation of :class:`PasswordHasherPort`."""

    def hash(self, plaintext: str) -> str:
        """Return a bcrypt hash for the plaintext password."""
        return hash_password(plaintext)

    def verify(self, plaintext: str, hashed: str) -> bool:
        """Return ``True`` if ``plaintext`` matches ``hashed``."""
        return verify_password(plaintext, hashed)
