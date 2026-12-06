"""WorkspaceMember domain entity — Layer 1."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

WorkspaceRole = Literal["OWNER", "EDITOR", "VIEWER"]


@dataclass
class WorkspaceMember:
    """A user's membership in a workspace.

    Attributes:
        id: Time-ordered UUID primary key.
        workspace_id: The workspace this membership belongs to.
        user_id: The member user.
        role: Permission tier — one of ``OWNER``, ``EDITOR``, ``VIEWER``.
        created_at: When the membership was created.
    """

    id: UUID
    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRole
    created_at: datetime | None = None

    @property
    def is_owner(self) -> bool:
        """Return ``True`` if this membership carries the OWNER role."""
        return self.role == "OWNER"
