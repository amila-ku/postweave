"""LogoutUseCase — Layer 2.

Revokes the supplied refresh token. Idempotent — unknown tokens succeed
silently so logout endpoints never leak token validity information.
"""

from __future__ import annotations

from dataclasses import dataclass

from ._token_service import hash_refresh_token
from .ports import RefreshTokenRepository


@dataclass
class LogoutInput:
    """Input DTO for :class:`LogoutUseCase`."""

    refresh_token: str


@dataclass
class LogoutOutput:
    """Output DTO returned by :class:`LogoutUseCase`."""

    revoked: bool


class LogoutUseCase:
    """Revoke the supplied refresh token."""

    def __init__(self, refresh_token_repo: RefreshTokenRepository) -> None:
        """Wire the use case with its output port."""
        self._refresh_token_repo = refresh_token_repo

    async def execute(self, input_dto: LogoutInput) -> LogoutOutput:
        """Revoke ``refresh_token`` if it exists; succeed silently otherwise."""
        token_hash = hash_refresh_token(input_dto.refresh_token)
        record = await self._refresh_token_repo.find_by_hash(token_hash)
        if record is None or record.revoked_at is not None:
            return LogoutOutput(revoked=False)
        await self._refresh_token_repo.revoke(record)
        return LogoutOutput(revoked=True)
