"""Controllers — Layer 3.

Translate HTTP request payloads into use-case input DTOs and call the
matching use case. Routers (Layer 4) call these and pass the result to a
Presenter.
"""

from __future__ import annotations

from uuid import UUID

from ..use_cases.get_me import GetMeInput, GetMeOutput, GetMeUseCase
from ..use_cases.login import LoginInput, LoginOutput, LoginUseCase
from ..use_cases.logout import LogoutInput, LogoutOutput, LogoutUseCase
from ..use_cases.refresh_tokens import (
    RefreshTokensInput,
    RefreshTokensOutput,
    RefreshTokensUseCase,
)
from ..use_cases.sign_up import SignUpInput, SignUpOutput, SignUpUseCase


class SignUpController:
    """Bridge ``POST /auth/signup`` to :class:`SignUpUseCase`."""

    def __init__(self, use_case: SignUpUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
        workspace_name: str | None = None,
    ) -> SignUpOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            SignUpInput(
                email=email,
                password=password,
                full_name=full_name,
                workspace_name=workspace_name,
            )
        )


class LoginController:
    """Bridge ``POST /auth/login`` to :class:`LoginUseCase`."""

    def __init__(self, use_case: LoginUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        email: str,
        password: str,
        workspace_id: UUID | None = None,
    ) -> LoginOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            LoginInput(email=email, password=password, workspace_id=workspace_id)
        )


class RefreshTokensController:
    """Bridge ``POST /auth/refresh`` to :class:`RefreshTokensUseCase`."""

    def __init__(self, use_case: RefreshTokensUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self, *, refresh_token: str, workspace_id: UUID | None = None
    ) -> RefreshTokensOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            RefreshTokensInput(refresh_token=refresh_token, workspace_id=workspace_id)
        )


class LogoutController:
    """Bridge ``POST /auth/logout`` to :class:`LogoutUseCase`."""

    def __init__(self, use_case: LogoutUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, refresh_token: str) -> LogoutOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(LogoutInput(refresh_token=refresh_token))


class GetMeController:
    """Bridge ``GET /auth/me`` to :class:`GetMeUseCase`."""

    def __init__(self, use_case: GetMeUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(self, *, user_id: UUID) -> GetMeOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(GetMeInput(user_id=user_id))
