"""GetMeUseCase — Layer 2.

Returns the active :class:`User` aggregate for the caller. Powers
``GET /auth/me`` for client-side profile rehydration.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import UserNotFoundError
from ..entities.user import User
from .ports import UserRepository, WorkspaceAccessPort


@dataclass
class GetMeInput:
    """Input DTO for :class:`GetMeUseCase`."""

    user_id: UUID


@dataclass
class GetMeOutput:
    """Output DTO returned by :class:`GetMeUseCase`."""

    user: User
    default_workspace_id: UUID | None


class GetMeUseCase:
    """Look up the calling user's profile."""

    def __init__(self, user_repo: UserRepository, workspace_access: WorkspaceAccessPort) -> None:
        """Wire the use case with its ports."""
        self._user_repo = user_repo
        self._workspace_access = workspace_access

    async def execute(self, input_dto: GetMeInput) -> GetMeOutput:
        """Fetch and return the user.

        Raises:
            UserNotFoundError: row missing or soft-deleted.
        """
        user = await self._user_repo.get_by_id(input_dto.user_id)
        if user is None or not user.is_active:
            raise UserNotFoundError(f"User {input_dto.user_id} not found")
        default_workspace_id = await self._workspace_access.default_workspace_id(user.id)
        return GetMeOutput(user=user, default_workspace_id=default_workspace_id)
