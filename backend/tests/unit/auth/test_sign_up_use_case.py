"""Unit tests for :class:`SignUpUseCase`.

All output ports are mocked with :class:`unittest.mock.AsyncMock` — no I/O,
no DB, no real crypto. ``core.security.create_token`` is patched so the
test does not require an RSA key.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from modules.auth.entities.exceptions import EmailAlreadyRegisteredError
from modules.auth.entities.user import User
from modules.auth.use_cases.ports import (
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceCreationPort,
    WorkspaceCreationResult,
)
from modules.auth.use_cases.sign_up import SignUpInput, SignUpUseCase


def _build_hasher() -> PasswordHasherPort:
    """Return a hasher port whose ``hash``/``verify`` are deterministic stubs."""
    hasher = MagicMock(spec=PasswordHasherPort)
    hasher.hash.return_value = "hashed::value"
    hasher.verify.return_value = True
    return hasher


def _build_user_repo() -> AsyncMock:
    """Return an :class:`AsyncMock` typed as :class:`UserRepository`."""
    repo = AsyncMock(spec=UserRepository)
    repo.get_by_email.return_value = None
    repo.get_by_id.return_value = None
    return repo


def _build_refresh_repo() -> AsyncMock:
    """Return an :class:`AsyncMock` typed as :class:`RefreshTokenRepository`."""
    return AsyncMock(spec=RefreshTokenRepository)


def _build_workspace_port(workspace_id: UUID | None = None) -> AsyncMock:
    """Return an :class:`AsyncMock` typed as :class:`WorkspaceCreationPort`."""
    port = AsyncMock(spec=WorkspaceCreationPort)
    port.create_default_workspace.return_value = WorkspaceCreationResult(
        workspace_id=workspace_id or uuid4(),
        name="Test Workspace",
        slug="test-workspace",
    )
    return port


@pytest.mark.unit
async def test_sign_up_happy_path_creates_user_workspace_and_tokens() -> None:
    """End-to-end happy path returns a user, workspace id, and token pair."""
    user_repo = _build_user_repo()
    refresh_repo = _build_refresh_repo()
    hasher = _build_hasher()
    workspace_id = uuid4()
    workspace_port = _build_workspace_port(workspace_id=workspace_id)

    with patch(
        "modules.auth.use_cases._token_service.create_token",
        return_value="fake.jwt",
    ):
        use_case = SignUpUseCase(
            user_repo=user_repo,
            refresh_token_repo=refresh_repo,
            password_hasher=hasher,
            workspace_creator=workspace_port,
        )
        output = await use_case.execute(
            SignUpInput(
                email=" Alice@Example.COM ",
                password="hunter2hunter2",
                full_name="Alice",
            )
        )

    assert output.user.email == "alice@example.com"
    assert output.user.password_hash == "hashed::value"
    assert output.user.full_name == "Alice"
    assert output.workspace_id == workspace_id
    assert output.tokens.access_token == "fake.jwt"
    assert output.tokens.refresh_token  # non-empty
    user_repo.save.assert_awaited_once()
    refresh_repo.save.assert_awaited_once()
    workspace_port.create_default_workspace.assert_awaited_once()
    hasher.hash.assert_called_once_with("hunter2hunter2")


@pytest.mark.unit
async def test_sign_up_rejects_existing_email() -> None:
    """Sign-up raises when the email is already registered."""
    existing = User(
        id=uuid4(),
        email="bob@example.com",
        password_hash="x",
        full_name="Bob",
    )
    user_repo = _build_user_repo()
    user_repo.get_by_email.return_value = existing

    use_case = SignUpUseCase(
        user_repo=user_repo,
        refresh_token_repo=_build_refresh_repo(),
        password_hasher=_build_hasher(),
        workspace_creator=_build_workspace_port(),
    )

    with pytest.raises(EmailAlreadyRegisteredError):
        await use_case.execute(
            SignUpInput(
                email="bob@example.com",
                password="hunter2hunter2",
                full_name="Bob",
            )
        )
    user_repo.save.assert_not_awaited()


@pytest.mark.unit
async def test_sign_up_uses_default_workspace_name_when_omitted() -> None:
    """Workspace name defaults to ``"<full name>'s Workspace"`` when blank."""
    user_repo = _build_user_repo()
    refresh_repo = _build_refresh_repo()
    workspace_port = _build_workspace_port()

    with patch(
        "modules.auth.use_cases._token_service.create_token",
        return_value="fake.jwt",
    ):
        use_case = SignUpUseCase(
            user_repo=user_repo,
            refresh_token_repo=refresh_repo,
            password_hasher=_build_hasher(),
            workspace_creator=workspace_port,
        )
        await use_case.execute(
            SignUpInput(
                email="carol@example.com",
                password="hunter2hunter2",
                full_name="Carol",
                workspace_name=None,
            )
        )

    args = workspace_port.create_default_workspace.await_args
    assert args is not None
    request = args.args[0]
    assert request.name == "Carol's Workspace"
