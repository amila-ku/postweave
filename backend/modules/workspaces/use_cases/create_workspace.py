"""CreateWorkspaceUseCase — Layer 2.

Builds a workspace plus its initial OWNER membership row atomically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.exceptions import SlugAlreadyExistsError
from ..entities.workspace import Workspace, validate_timezone, validate_workspace_name
from ..entities.workspace_member import WorkspaceMember
from .ports import WorkspaceMemberRepository, WorkspaceRepository

_SLUG_NORMALISE_RE = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    """Return a URL-safe slug for the given workspace name."""
    base = _SLUG_NORMALISE_RE.sub("-", name.lower()).strip("-")
    return base or "workspace"


@dataclass
class CreateWorkspaceInput:
    """Input DTO for :class:`CreateWorkspaceUseCase`."""

    name: str
    owner_id: UUID
    default_timezone: str = "UTC"


@dataclass
class CreateWorkspaceOutput:
    """Output DTO returned by :class:`CreateWorkspaceUseCase`."""

    workspace_id: UUID
    name: str
    slug: str
    owner_id: UUID
    default_timezone: str
    created_at: datetime


class CreateWorkspaceUseCase:
    """Create a workspace and seed the owner WorkspaceMember row."""

    _MAX_SLUG_ATTEMPTS: int = 50

    def __init__(
        self,
        workspace_repo: WorkspaceRepository,
        member_repo: WorkspaceMemberRepository,
    ) -> None:
        """Wire the use case with persistence ports."""
        self._workspace_repo = workspace_repo
        self._member_repo = member_repo

    async def execute(self, input_dto: CreateWorkspaceInput) -> CreateWorkspaceOutput:
        """Create the workspace, assigning the caller as OWNER.

        Generates a unique slug by suffixing ``-2``, ``-3``, ... up to
        :attr:`_MAX_SLUG_ATTEMPTS` collisions before giving up with
        :class:`SlugAlreadyExistsError`.
        """
        name = validate_workspace_name(input_dto.name)
        default_timezone = validate_timezone(input_dto.default_timezone or "UTC")
        slug = await self._unique_slug(_slugify(name))
        now = datetime.now(UTC)
        workspace = Workspace(
            id=new_id(),
            name=name,
            slug=slug,
            owner_id=input_dto.owner_id,
            default_timezone=default_timezone,
            created_at=now,
        )
        await self._workspace_repo.save(workspace)

        owner_member = WorkspaceMember(
            id=new_id(),
            workspace_id=workspace.id,
            user_id=input_dto.owner_id,
            role="OWNER",
            created_at=now,
        )
        await self._member_repo.save(owner_member)

        return CreateWorkspaceOutput(
            workspace_id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            owner_id=workspace.owner_id,
            default_timezone=workspace.default_timezone,
            created_at=now,
        )

    async def _unique_slug(self, base: str) -> str:
        """Find an unused slug derived from ``base`` (suffixed if necessary)."""
        candidate = base
        for attempt in range(2, self._MAX_SLUG_ATTEMPTS + 2):
            existing = await self._workspace_repo.get_by_slug(candidate)
            if existing is None:
                return candidate
            candidate = f"{base}-{attempt}"
        raise SlugAlreadyExistsError(
            f"Could not allocate a unique slug starting from '{base}' "
            f"after {self._MAX_SLUG_ATTEMPTS} attempts"
        )
