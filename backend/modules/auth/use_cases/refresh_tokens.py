"""RefreshTokensUseCase — Layer 2.

Implements ADR-003 refresh-token rotation: each successful refresh revokes
the supplied token and issues a brand-new pair. If a revoked or expired
token is presented we raise — this is the signal NextAuth uses to force the
user back through login.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from ..entities.exceptions import (
    RefreshTokenExpiredError,
    RefreshTokenRevokedError,
    UserNotFoundError,
)
from ._token_service import hash_refresh_token, issue_token_pair, resolve_workspace
from .ports import (
    IssuedTokens,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
)


@dataclass
class RefreshTokensInput:
    """Input DTO for :class:`RefreshTokensUseCase`."""

    refresh_token: str
    workspace_id: UUID | None = None


@dataclass
class RefreshTokensOutput:
    """Output DTO returned by :class:`RefreshTokensUseCase`."""

    user_id: UUID
    tokens: IssuedTokens
    workspace_id: UUID | None


class RefreshTokensUseCase:
    """Rotate refresh tokens — revoke the old, issue a new pair."""

    def __init__(
        self,
        refresh_token_repo: RefreshTokenRepository,
        user_repo: UserRepository,
        workspace_access: WorkspaceAccessPort,
    ) -> None:
        """Wire the use case with its output ports."""
        self._refresh_token_repo = refresh_token_repo
        self._user_repo = user_repo
        self._workspace_access = workspace_access

    async def execute(self, input_dto: RefreshTokensInput) -> RefreshTokensOutput:
        """Run the refresh-rotation flow.

        Raises:
            RefreshTokenRevokedError: token not found, already revoked, or
                belongs to a user that no longer exists.
            RefreshTokenExpiredError: token is past its expiry timestamp.
            UserNotFoundError: token row exists but its user does not.
            WorkspaceAccessDeniedError: the requested workspace isn't one of
                the user's. Checked before rotating, so the presented refresh
                token stays valid.
        """
        token_hash = hash_refresh_token(input_dto.refresh_token)
        record = await self._refresh_token_repo.find_by_hash(token_hash)
        if record is None or record.revoked_at is not None:
            raise RefreshTokenRevokedError("Refresh token is invalid or revoked")

        now = datetime.now(UTC)
        if record.expires_at <= now:
            raise RefreshTokenExpiredError("Refresh token has expired")

        user = await self._user_repo.get_by_id(record.user_id)
        if user is None or not user.is_active:
            # Token outlived its user — treat as compromise; nuke active tokens.
            await self._refresh_token_repo.revoke_all_for_user(record.user_id)
            raise UserNotFoundError("User no longer exists")

        workspace_id = await resolve_workspace(
            user_id=user.id,
            requested=input_dto.workspace_id,
            workspace_access=self._workspace_access,
        )

        # Rotate: revoke first so re-use of the old token still fails even if
        # the issue path errors before commit (defence-in-depth — outer
        # transaction will roll back the revoke alongside the new row).
        await self._refresh_token_repo.revoke(record)

        tokens = await issue_token_pair(
            user_id=user.id,
            workspace_id=workspace_id,
            refresh_token_repo=self._refresh_token_repo,
            email=user.email,
        )
        return RefreshTokensOutput(user_id=user.id, tokens=tokens, workspace_id=workspace_id)
