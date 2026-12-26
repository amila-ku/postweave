"""FastAPI dependency wiring for the workspaces module — Layer 4."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_db_session

from ..interface_adapters.repositories import (
    SQLAlchemyWorkspaceMemberRepository,
    SQLAlchemyWorkspaceRepository,
)
from ..use_cases.create_workspace import CreateWorkspaceUseCase
from ..use_cases.delete_workspace import DeleteWorkspaceUseCase
from ..use_cases.get_current_workspace import GetCurrentWorkspaceUseCase
from ..use_cases.get_my_workspaces import GetMyWorkspacesUseCase
from ..use_cases.ports import WorkspaceMemberRepository, WorkspaceRepository
from ..use_cases.update_workspace import UpdateWorkspaceUseCase


def get_workspace_repository(
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceRepository:
    """Return the SQLAlchemy-backed :class:`WorkspaceRepository`."""
    return SQLAlchemyWorkspaceRepository(session)


def get_workspace_member_repository(
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceMemberRepository:
    """Return the SQLAlchemy-backed :class:`WorkspaceMemberRepository`."""
    return SQLAlchemyWorkspaceMemberRepository(session)


def get_create_workspace_use_case(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> CreateWorkspaceUseCase:
    """Return a configured :class:`CreateWorkspaceUseCase`."""
    return CreateWorkspaceUseCase(workspace_repo, member_repo)


def get_get_my_workspaces_use_case(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
) -> GetMyWorkspacesUseCase:
    """Return a configured :class:`GetMyWorkspacesUseCase`."""
    return GetMyWorkspacesUseCase(workspace_repo)


def get_delete_workspace_use_case(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> DeleteWorkspaceUseCase:
    """Return a configured :class:`DeleteWorkspaceUseCase`."""
    return DeleteWorkspaceUseCase(workspace_repo, member_repo)


def get_get_current_workspace_use_case(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> GetCurrentWorkspaceUseCase:
    """Return a wired :class:`GetCurrentWorkspaceUseCase`."""
    return GetCurrentWorkspaceUseCase(workspace_repo, member_repo)


def get_update_workspace_use_case(
    workspace_repo: WorkspaceRepository = Depends(get_workspace_repository),
    member_repo: WorkspaceMemberRepository = Depends(get_workspace_member_repository),
) -> UpdateWorkspaceUseCase:
    """Return a wired :class:`UpdateWorkspaceUseCase`."""
    return UpdateWorkspaceUseCase(workspace_repo, member_repo)
