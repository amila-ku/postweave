"""OAuthState entity — Layer 1.

Short-lived CSRF token issued during OAuth init and validated on the
callback (§8.5). Persisted for 10 minutes; deleted/consumed on callback.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from .channel import Platform


@dataclass
class OAuthState:
    """A single in-flight OAuth handshake.

    Attributes:
        id: Time-ordered UUID primary key.
        user_id: The user who initiated the connect flow.
        workspace_id: The active workspace the channel will be attached to.
        platform: Target social platform.
        state: Random urlsafe token sent to the provider in ``state``.
        code_verifier: PKCE verifier (Twitter / TikTok); ``None`` for IG/FB.
        consumed: True after the callback successfully exchanges the code.
        expires_at: UTC timestamp after which the state is no longer valid.
        created_at: Audit timestamp.
    """

    id: UUID
    user_id: UUID
    workspace_id: UUID
    platform: Platform
    state: str
    expires_at: datetime
    code_verifier: str | None = None
    consumed: bool = False
    created_at: datetime | None = None

    def is_expired(self, *, now: datetime | None = None) -> bool:
        """Return ``True`` if the state has aged past ``expires_at``."""
        now = now or datetime.now(UTC)
        return now >= self.expires_at

    def mark_consumed(self) -> None:
        """Flip ``consumed=True`` after a successful code exchange."""
        self.consumed = True
