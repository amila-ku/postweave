"""Authenticated-user DTO shared across modules.

The auth dependency yields a `CurrentUser` so other modules avoid importing
auth use cases directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class CurrentUser:
    """Resolved caller identity from a verified JWT."""

    user_id: UUID
    email: str
    workspace_id: UUID | None = None
