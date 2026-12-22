"""InitOAuthUseCase — Layer 2.

Begins the OAuth handshake: mints a CSRF ``state`` (and a PKCE
``code_verifier`` for Twitter / TikTok), persists an :class:`OAuthState`
row, then asks the platform's :class:`ChannelOAuthPort` for its hosted
authorize URL.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from shared.ids import new_id

from ..entities.channel import Platform
from ..entities.oauth_state import OAuthState
from .ports import ChannelOAuthPort, OAuthStateRepository

# Platforms that require PKCE per §8 — keep this list in sync with each
# direct gateway's `build_authorize_url`. Provider-routed connects (ADR-016)
# ignore the verifier, so generating one for them is harmless.
_PKCE_PLATFORMS: frozenset[Platform] = frozenset({"twitter", "tiktok"})

OAUTH_STATE_TTL_MINUTES = 10
"""How long a CSRF state row is valid before being rejected."""


@dataclass
class InitOAuthInput:
    """Input DTO for :class:`InitOAuthUseCase`."""

    user_id: UUID
    workspace_id: UUID
    platform: Platform


@dataclass
class InitOAuthOutput:
    """Output DTO returned by :class:`InitOAuthUseCase`."""

    authorize_url: str
    state: str
    expires_at: datetime


def _generate_state() -> str:
    """Return a urlsafe 256-bit random token suitable for OAuth ``state``."""
    return secrets.token_urlsafe(32)


def _generate_pkce_pair() -> tuple[str, str]:
    """Generate a (code_verifier, code_challenge) PKCE pair (S256).

    RFC 7636: the verifier is a 43..128 char urlsafe string; the challenge
    is the base64url-encoded SHA256 of the verifier (no padding).
    """
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def _pkce_challenge_for(verifier: str) -> str:
    """Return the S256 PKCE challenge for ``verifier`` (used by gateways)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


class InitOAuthUseCase:
    """Start an OAuth flow: persist state, return authorize URL."""

    def __init__(
        self,
        state_repo: OAuthStateRepository,
        oauth_port: ChannelOAuthPort,
    ) -> None:
        """Wire the use case with its persistence + gateway ports."""
        self._state_repo = state_repo
        self._oauth_port = oauth_port

    async def execute(self, input_dto: InitOAuthInput) -> InitOAuthOutput:
        """Generate state + (optional) PKCE pair, persist, return authorize URL."""
        state_value = _generate_state()
        code_verifier: str | None = None
        if input_dto.platform in _PKCE_PLATFORMS:
            code_verifier, _ = _generate_pkce_pair()

        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=OAUTH_STATE_TTL_MINUTES)
        row = OAuthState(
            id=new_id(),
            user_id=input_dto.user_id,
            workspace_id=input_dto.workspace_id,
            platform=input_dto.platform,
            state=state_value,
            code_verifier=code_verifier,
            consumed=False,
            expires_at=expires_at,
            created_at=now,
        )
        await self._state_repo.save(row)

        authorize_url = await self._oauth_port.build_authorize_url(
            state=state_value,
            code_verifier=code_verifier,
            tenant_id=str(input_dto.workspace_id),
        )
        return InitOAuthOutput(
            authorize_url=authorize_url,
            state=state_value,
            expires_at=expires_at,
        )
