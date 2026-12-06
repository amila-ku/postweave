"""SignUpUseCase — Layer 2.

Creates a new :class:`User`, seeds a default workspace via the
:class:`WorkspaceCreationPort`, persists a refresh token, and returns the
issued access/refresh pair.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.exceptions import EmailAlreadyRegisteredError
from ..entities.user import User
from ._token_service import issue_token_pair
from .ports import (
    IssuedTokens,
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceCreationPort,
    WorkspaceCreationRequest,
)


@dataclass
class SignUpInput:
    """Input DTO for :class:`SignUpUseCase`."""

    email: str
    password: str
    full_name: str | None = None
    workspace_name: str | None = None


@dataclass
class SignUpOutput:
    """Output DTO returned by :class:`SignUpUseCase`."""

    user: User
    workspace_id: UUID
    tokens: IssuedTokens


def _default_workspace_name(user: User) -> str:
    """Return a sensible default workspace name when none is supplied."""
    if user.full_name:
        return f"{user.full_name}'s Workspace"
    local_part = user.email.split("@", 1)[0]
    return f"{local_part}'s Workspace"


class SignUpUseCase:
    """Register a new user and provision a default workspace."""

    def __init__(
        self,
        user_repo: UserRepository,
        refresh_token_repo: RefreshTokenRepository,
        password_hasher: PasswordHasherPort,
        workspace_creator: WorkspaceCreationPort,
    ) -> None:
        """Wire the use case with its output ports."""
        self._user_repo = user_repo
        self._refresh_token_repo = refresh_token_repo
        self._password_hasher = password_hasher
        self._workspace_creator = workspace_creator

    async def execute(self, input_dto: SignUpInput) -> SignUpOutput:
        """Run the sign-up flow.

        Raises:
            EmailAlreadyRegisteredError: another active user owns the email.
        """
        email = input_dto.email.strip().lower()
        existing = await self._user_repo.get_by_email(email)
        if existing is not None:
            raise EmailAlreadyRegisteredError(f"An account already exists for {email}")

        now = datetime.now(UTC)
        user = User(
            id=new_id(),
            email=email,
            password_hash=self._password_hasher.hash(input_dto.password),
            full_name=(input_dto.full_name or "").strip() or None,
            email_verified_at=None,
            created_at=now,
        )
        await self._user_repo.save(user)

        workspace_name = (input_dto.workspace_name or "").strip() or _default_workspace_name(user)
        workspace = await self._workspace_creator.create_default_workspace(
            WorkspaceCreationRequest(name=workspace_name, owner_id=user.id)
        )

        tokens = await issue_token_pair(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            refresh_token_repo=self._refresh_token_repo,
            email=user.email,
        )

        return SignUpOutput(user=user, workspace_id=workspace.workspace_id, tokens=tokens)
