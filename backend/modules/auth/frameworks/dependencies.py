"""FastAPI dependency wiring for the auth module — Layer 4."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session
from modules.workspaces.frameworks.dependencies import (
    get_workspace_member_repository,
    get_workspace_repository,
)
from modules.workspaces.use_cases.create_workspace import CreateWorkspaceUseCase
from modules.workspaces.use_cases.ports import (
    WorkspaceMemberRepository,
    WorkspaceRepository,
)

from ..interface_adapters.password_hasher import BcryptPasswordHasher
from ..interface_adapters.repositories import (
    SQLAlchemyRefreshTokenRepository,
    SQLAlchemyUserRepository,
)
from ..interface_adapters.workspace_bridge import (
    WorkspaceAccessBridge,
    WorkspaceCreationBridge,
)
from ..use_cases.get_me import GetMeUseCase
from ..use_cases.login import LoginUseCase
from ..use_cases.logout import LogoutUseCase
from ..use_cases.ports import (
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
    WorkspaceCreationPort,
)
from ..use_cases.refresh_tokens import RefreshTokensUseCase
from ..use_cases.sign_up import SignUpUseCase

# ---- Repository providers ---------------------------------------------------


def get_user_repository(
    session: AsyncSession = Depends(get_db_session),
) -> UserRepository:
    """Return the SQLAlchemy-backed :class:`UserRepository`."""
    return SQLAlchemyUserRepository(session)


def get_refresh_token_repository(
    session: AsyncSession = Depends(get_db_session),
) -> RefreshTokenRepository:
    """Return the SQLAlchemy-backed :class:`RefreshTokenRepository`."""
    return SQLAlchemyRefreshTokenRepository(session)


def get_password_hasher() -> PasswordHasherPort:
    """Return the bcrypt :class:`PasswordHasherPort` adapter."""
    return BcryptPasswordHasher()


# ---- Cross-module bridge ----------------------------------------------------


def get_workspace_creation_port(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> WorkspaceCreationPort:
    """Return the bridge that forwards sign-up to ``CreateWorkspaceUseCase``."""
    create_workspace = CreateWorkspaceUseCase(workspace_repo, member_repo)
    return WorkspaceCreationBridge(create_workspace)


def get_workspace_access_port(
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> WorkspaceAccessPort:
    """Return the bridge login/refresh/me use to check workspace membership."""
    return WorkspaceAccessBridge(member_repo)


# ---- Use case providers -----------------------------------------------------


def get_sign_up_use_case(
    user_repo: UserRepository = Depends(get_user_repository),
    refresh_token_repo: RefreshTokenRepository = Depends(get_refresh_token_repository),
    password_hasher: PasswordHasherPort = Depends(get_password_hasher),
    workspace_creator: WorkspaceCreationPort = Depends(get_workspace_creation_port),
) -> SignUpUseCase:
    """Return a configured :class:`SignUpUseCase`."""
    return SignUpUseCase(
        user_repo=user_repo,
        refresh_token_repo=refresh_token_repo,
        password_hasher=password_hasher,
        workspace_creator=workspace_creator,
    )


def get_login_use_case(
    user_repo: UserRepository = Depends(get_user_repository),
    refresh_token_repo: RefreshTokenRepository = Depends(get_refresh_token_repository),
    password_hasher: PasswordHasherPort = Depends(get_password_hasher),
    workspace_access: WorkspaceAccessPort = Depends(get_workspace_access_port),
) -> LoginUseCase:
    """Return a configured :class:`LoginUseCase`."""
    return LoginUseCase(
        user_repo=user_repo,
        refresh_token_repo=refresh_token_repo,
        password_hasher=password_hasher,
        workspace_access=workspace_access,
    )


def get_refresh_tokens_use_case(
    refresh_token_repo: RefreshTokenRepository = Depends(get_refresh_token_repository),
    user_repo: UserRepository = Depends(get_user_repository),
    workspace_access: WorkspaceAccessPort = Depends(get_workspace_access_port),
) -> RefreshTokensUseCase:
    """Return a configured :class:`RefreshTokensUseCase`."""
    return RefreshTokensUseCase(
        refresh_token_repo=refresh_token_repo,
        user_repo=user_repo,
        workspace_access=workspace_access,
    )


def get_logout_use_case(
    refresh_token_repo: RefreshTokenRepository = Depends(get_refresh_token_repository),
) -> LogoutUseCase:
    """Return a configured :class:`LogoutUseCase`."""
    return LogoutUseCase(refresh_token_repo=refresh_token_repo)


def get_get_me_use_case(
    user_repo: UserRepository = Depends(get_user_repository),
    workspace_access: WorkspaceAccessPort = Depends(get_workspace_access_port),
) -> GetMeUseCase:
    """Return a configured :class:`GetMeUseCase`."""
    return GetMeUseCase(user_repo=user_repo, workspace_access=workspace_access)
