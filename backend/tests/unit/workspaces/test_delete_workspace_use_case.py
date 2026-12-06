"""Unit tests for :class:`DeleteWorkspaceUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.workspaces.entities.exceptions import (
    NotAWorkspaceMemberError,
    WorkspaceNotFoundError,
)
from modules.workspaces.entities.workspace import Workspace
from modules.workspaces.entities.workspace_member import WorkspaceMember
from modules.workspaces.use_cases.delete_workspace import (
    DEFAULT_GRACE_PERIOD_DAYS,
    DeleteWorkspaceInput,
    DeleteWorkspaceUseCase,
)
from modules.workspaces.use_cases.ports import (
    WorkspaceMemberRepository,
    WorkspaceRepository,
)


def _build_workspace(owner_id) -> Workspace:
    """Build a fresh, undeleted workspace owned by ``owner_id``."""
    return Workspace(
        id=uuid4(),
        name="Acme",
        slug="acme",
        owner_id=owner_id,
        created_at=datetime.now(UTC),
    )


@pytest.mark.unit
async def test_delete_workspace_happy_path_schedules_purge() -> None:
    """An owner can delete; deleted_at + deletion_scheduled_at are set."""
    owner_id = uuid4()
    workspace = _build_workspace(owner_id)
    membership = WorkspaceMember(
        id=uuid4(),
        workspace_id=workspace.id,
        user_id=owner_id,
        role="OWNER",
        created_at=datetime.now(UTC),
    )

    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.get_by_id.return_value = workspace
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)
    member_repo.get.return_value = membership

    use_case = DeleteWorkspaceUseCase(workspace_repo, member_repo)
    output = await use_case.execute(
        DeleteWorkspaceInput(workspace_id=workspace.id, requested_by=owner_id)
    )

    assert output.deletion_scheduled_at > output.deleted_at
    gap_days = (output.deletion_scheduled_at - output.deleted_at).days
    assert gap_days == DEFAULT_GRACE_PERIOD_DAYS
    workspace_repo.save.assert_awaited_once()
    saved = workspace_repo.save.await_args.args[0]
    assert saved.deleted_at is not None
    assert saved.deletion_scheduled_at is not None


@pytest.mark.unit
async def test_delete_workspace_missing_workspace_raises() -> None:
    """A missing workspace raises :class:`WorkspaceNotFoundError`."""
    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.get_by_id.return_value = None
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)

    use_case = DeleteWorkspaceUseCase(workspace_repo, member_repo)
    with pytest.raises(WorkspaceNotFoundError):
        await use_case.execute(DeleteWorkspaceInput(workspace_id=uuid4(), requested_by=uuid4()))
    workspace_repo.save.assert_not_awaited()


@pytest.mark.unit
async def test_delete_workspace_rejects_non_owner() -> None:
    """A non-owner (editor) cannot delete the workspace."""
    owner_id = uuid4()
    other_id = uuid4()
    workspace = _build_workspace(owner_id)
    membership = WorkspaceMember(
        id=uuid4(),
        workspace_id=workspace.id,
        user_id=other_id,
        role="EDITOR",
        created_at=datetime.now(UTC),
    )

    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.get_by_id.return_value = workspace
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)
    member_repo.get.return_value = membership

    use_case = DeleteWorkspaceUseCase(workspace_repo, member_repo)
    with pytest.raises(NotAWorkspaceMemberError):
        await use_case.execute(
            DeleteWorkspaceInput(workspace_id=workspace.id, requested_by=other_id)
        )
    workspace_repo.save.assert_not_awaited()
