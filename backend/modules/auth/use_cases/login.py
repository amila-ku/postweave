"""LoginUseCase — Layer 2.

Verifies email + password and issues a new access/refresh token pair.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import InvalidCredentialsError
from ..entities.user import User
from ._token_service import issue_token_pair
from .ports import (
    IssuedTokens,
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
)


@dataclass
class LoginInput:
    """Input DTO for :class:`LoginUseCase`."""

    email: str
    password: str
    workspace_id: UUID | None = None


@dataclass
class LoginOutput:
    """Output DTO returned by :class:`LoginUseCase`."""

    user: User
    tokens: IssuedTokens


class LoginUseCase:
    """Authenticate a user and issue a fresh token pair."""

    def __init__(
        self,
        user_repo: UserRepository,
        refresh_token_repo: RefreshTokenRepository,
        password_hasher: PasswordHasherPort,
    ) -> None:
        """Wire the use case with its output ports."""
        self._user_repo = user_repo
        self._refresh_token_repo = refresh_token_repo
        self._password_hasher = password_hasher

    async def execute(self, input_dto: LoginInput) -> LoginOutput:
        """Run the login flow.

        Raises:
            InvalidCredentialsError: email/password mismatch or user missing.
                The same error type is raised on either branch to avoid
                leaking which factor failed (account enumeration defence).
        """
        email = input_dto.email.strip().lower()
        user = await self._user_repo.get_by_email(email)
        if user is None or not user.is_active:
            raise InvalidCredentialsError("Invalid email or password")

        if not self._password_hasher.verify(input_dto.password, user.password_hash):
            raise InvalidCredentialsError("Invalid email or password")

        tokens = await issue_token_pair(
            user_id=user.id,
            workspace_id=input_dto.workspace_id,
            refresh_token_repo=self._refresh_token_repo,
            email=user.email,
        )
        return LoginOutput(user=user, tokens=tokens)
