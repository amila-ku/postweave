"""Workspace domain entities — Layer 1 (no outward dependencies)."""

from .exceptions import (
    NotAWorkspaceMemberError,
    OnlyOwnerCanDeleteError,
    SlugAlreadyExistsError,
    WorkspaceNotFoundError,
)
from .workspace import Workspace
from .workspace_member import WorkspaceMember, WorkspaceRole

__all__ = [
    "NotAWorkspaceMemberError",
    "OnlyOwnerCanDeleteError",
    "SlugAlreadyExistsError",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceNotFoundError",
    "WorkspaceRole",
]
