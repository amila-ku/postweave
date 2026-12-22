"""Internal helpers shared by sign-up / login / refresh use cases — Layer 2.

These functions sit at Layer 2 — they call into ``core.security`` (a
cross-cutting framework concern, similar to how use cases may use the stdlib).
The refresh token is opaque random bytes; only its sha256 hash is persisted.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from core.config import settings
from core.security import create_token
from shared.ids import new_id

from ..entities.exceptions import WorkspaceAccessDeniedError
from ..entities.refresh_token import RefreshToken
from .ports import IssuedTokens, RefreshTokenRepository, WorkspaceAccessPort


def hash_refresh_token(raw_token: str) -> str:
    """Return the sha256 hex digest of a raw refresh-token string."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    """Return a cryptographically strong opaque refresh-token string."""
    return secrets.token_urlsafe(48)


async def resolve_workspace(
    *,
    user_id: UUID,
    requested: UUID | None,
    workspace_access: WorkspaceAccessPort,
) -> UUID | None:
    """Pick the workspace to sign into the access token.

    An explicitly requested workspace must be one the user belongs to;
    otherwise the user's default workspace is used (``None`` if they have none).

    Raises:
        WorkspaceAccessDeniedError: the requested workspace isn't one of the user's.
    """
    if requested is not None:
        if not await workspace_access.is_member(user_id, requested):
            raise WorkspaceAccessDeniedError("You don't have access to that workspace")
        return requested
    return await workspace_access.default_workspace_id(user_id)


async def issue_token_pair(
    *,
    user_id: UUID,
    workspace_id: UUID | None,
    refresh_token_repo: RefreshTokenRepository,
    email: str,
) -> IssuedTokens:
    """Issue an access+refresh token pair and persist the refresh-token hash.

    The raw refresh token is returned to the caller exactly once — only its
    sha256 hash is persisted (ADR-003).
    """
    workspace_str = str(workspace_id) if workspace_id else None
    access_token = create_token(
        subject=str(user_id),
        token_type="access",
        workspace_id=workspace_str,
        extra_claims={"email": email},
    )
    raw_refresh = generate_refresh_token()
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.jwt_refresh_token_expire_days)
    refresh_record = RefreshToken(
        id=new_id(),
        user_id=user_id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=expires_at,
        created_at=now,
    )
    await refresh_token_repo.save(refresh_record)
    return IssuedTokens(
        access_token=access_token,
        refresh_token=raw_refresh,
        refresh_token_expires_at=expires_at,
    )
