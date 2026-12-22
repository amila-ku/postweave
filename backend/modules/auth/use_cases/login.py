"""LoginUseCase — Layer 2.

Verifies email + password and issues a new access/refresh token pair scoped
to a workspace the user belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import InvalidCredentialsError
from ..entities.user import User
from ._token_service import issue_token_pair, resolve_workspace
from .ports import (
    IssuedTokens,
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
)

# Plaintext hashed once per process for the unknown-email path (see execute()).
_DUMMY_PASSWORD = "postweave-timing-equaliser"


@dataclass
class LoginInput:
    """Input DTO for :class:`LoginUseCase`.

    ``workspace_id`` optionally asks for a token scoped to a specific
    workspace; when omitted the user's default workspace is used.
    """

    email: str
    password: str
    workspace_id: UUID | None = None


@dataclass
class LoginOutput:
    """Output DTO returned by :class:`LoginUseCase`."""

    user: User
    tokens: IssuedTokens
    workspace_id: UUID | None


class LoginUseCase:
    """Authenticate a user and issue a fresh, workspace-scoped token pair."""

    _dummy_hash: str | None = None

    def __init__(
        self,
        user_repo: UserRepository,
        refresh_token_repo: RefreshTokenRepository,
        password_hasher: PasswordHasherPort,
        workspace_access: WorkspaceAccessPort,
    ) -> None:
        """Wire the use case with its output ports."""
        self._user_repo = user_repo
        self._refresh_token_repo = refresh_token_repo
        self._password_hasher = password_hasher
        self._workspace_access = workspace_access

    def _verify_against_dummy(self, password: str) -> None:
        """Spend the same bcrypt time as a real check, so timing doesn't reveal unknown emails."""
        if LoginUseCase._dummy_hash is None:
            LoginUseCase._dummy_hash = self._password_hasher.hash(_DUMMY_PASSWORD)
        self._password_hasher.verify(password, LoginUseCase._dummy_hash)

    async def execute(self, input_dto: LoginInput) -> LoginOutput:
        """Run the login flow.

        Raises:
            InvalidCredentialsError: email/password mismatch or user missing.
                The same error (and comparable timing) on either branch, so
                callers can't tell which factor failed (account enumeration).
            WorkspaceAccessDeniedError: credentials are valid but the
                requested workspace isn't one of the user's.
        """
        email = input_dto.email.strip().lower()
        user = await self._user_repo.get_by_email(email)
        if user is None or not user.is_active:
            self._verify_against_dummy(input_dto.password)
            raise InvalidCredentialsError("Invalid email or password")

        if not self._password_hasher.verify(input_dto.password, user.password_hash):
            raise InvalidCredentialsError("Invalid email or password")

        workspace_id = await resolve_workspace(
            user_id=user.id,
            requested=input_dto.workspace_id,
            workspace_access=self._workspace_access,
        )
        tokens = await issue_token_pair(
            user_id=user.id,
            workspace_id=workspace_id,
            refresh_token_repo=self._refresh_token_repo,
            email=user.email,
        )
        return LoginOutput(user=user, tokens=tokens, workspace_id=workspace_id)
