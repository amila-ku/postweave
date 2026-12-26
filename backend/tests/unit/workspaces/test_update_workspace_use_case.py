"""Unit tests for reading and updating the current workspace's settings."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.workspaces.entities.exceptions import (
    InvalidWorkspaceSettingsError,
    NotAWorkspaceMemberError,
    OnlyOwnerCanUpdateError,
    WorkspaceNotFoundError,
)
from modules.workspaces.entities.workspace import Workspace
from modules.workspaces.entities.workspace_member import WorkspaceMember, WorkspaceRole
from modules.workspaces.use_cases.create_workspace import (
    CreateWorkspaceInput,
    CreateWorkspaceUseCase,
)
from modules.workspaces.use_cases.get_current_workspace import (
    GetCurrentWorkspaceInput,
    GetCurrentWorkspaceUseCase,
)
from modules.workspaces.use_cases.update_workspace import (
    UpdateWorkspaceInput,
    UpdateWorkspaceUseCase,
)


def _setup(role: WorkspaceRole | None = "OWNER") -> tuple[Workspace, AsyncMock, AsyncMock, object]:
    """A workspace, its repos, and a user holding ``role`` (None = not a member)."""
    user_id = uuid4()
    workspace = Workspace(
        id=uuid4(),
        name="My Workspace",
        slug="my-workspace",
        owner_id=user_id,
        created_at=datetime.now(UTC),
    )
    workspace_repo = AsyncMock()
    workspace_repo.get_by_id.return_value = workspace
    member_repo = AsyncMock()
    member_repo.get.return_value = (
        WorkspaceMember(id=uuid4(), workspace_id=workspace.id, user_id=user_id, role=role)
        if role
        else None
    )
    return workspace, workspace_repo, member_repo, user_id


@pytest.mark.unit
async def test_owner_updates_name_and_timezone_slug_unchanged() -> None:
    """The owner's change is saved; the slug stays so links keep working."""
    workspace, workspace_repo, member_repo, user_id = _setup()

    output = await UpdateWorkspaceUseCase(workspace_repo, member_repo).execute(
        UpdateWorkspaceInput(
            workspace_id=workspace.id,
            requested_by=user_id,
            name="  Acme Social  ",
            default_timezone="Asia/Colombo",
        )
    )

    workspace_repo.update_settings.assert_awaited_once_with(
        workspace.id, name="Acme Social", default_timezone="Asia/Colombo"
    )
    workspace_repo.save.assert_not_awaited()
    assert output.workspace.name == "Acme Social"
    assert output.workspace.default_timezone == "Asia/Colombo"
    assert output.workspace.slug == "my-workspace"
    assert output.role == "OWNER"


@pytest.mark.unit
async def test_omitted_fields_stay_unchanged() -> None:
    """Sending only the timezone keeps the name and writes only the timezone.

    Writing only the sent field means a concurrent name change isn't
    overwritten with the stale name loaded here.
    """
    workspace, workspace_repo, member_repo, user_id = _setup()

    await UpdateWorkspaceUseCase(workspace_repo, member_repo).execute(
        UpdateWorkspaceInput(
            workspace_id=workspace.id, requested_by=user_id, default_timezone="Europe/London"
        )
    )

    assert workspace.name == "My Workspace"
    assert workspace.default_timezone == "Europe/London"
    workspace_repo.update_settings.assert_awaited_once_with(
        workspace.id, name=None, default_timezone="Europe/London"
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("name", "tz"),
    [("   ", None), ("x" * 121, None), (None, "Mars/Olympus"), (None, "utc")],
)
async def test_invalid_settings_are_rejected_and_nothing_changes(
    name: str | None, tz: str | None
) -> None:
    """Empty/too-long names and unknown timezones are rejected before saving."""
    workspace, workspace_repo, member_repo, user_id = _setup()

    with pytest.raises(InvalidWorkspaceSettingsError):
        await UpdateWorkspaceUseCase(workspace_repo, member_repo).execute(
            UpdateWorkspaceInput(
                workspace_id=workspace.id, requested_by=user_id, name=name, default_timezone=tz
            )
        )

    workspace_repo.update_settings.assert_not_awaited()
    assert (workspace.name, workspace.default_timezone) == ("My Workspace", "UTC")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("role", "error"),
    [
        ("EDITOR", OnlyOwnerCanUpdateError),
        ("VIEWER", OnlyOwnerCanUpdateError),
        (None, NotAWorkspaceMemberError),
    ],
)
async def test_only_the_owner_can_update(
    role: WorkspaceRole | None, error: type[Exception]
) -> None:
    """Editors, viewers and non-members can't change settings."""
    workspace, workspace_repo, member_repo, user_id = _setup(role)

    with pytest.raises(error):
        await UpdateWorkspaceUseCase(workspace_repo, member_repo).execute(
            UpdateWorkspaceInput(workspace_id=workspace.id, requested_by=user_id, name="Nope")
        )
    workspace_repo.update_settings.assert_not_awaited()


@pytest.mark.unit
async def test_get_current_returns_workspace_and_role() -> None:
    """The settings page gets the real values and the caller's role."""
    workspace, workspace_repo, member_repo, user_id = _setup("EDITOR")

    output = await GetCurrentWorkspaceUseCase(workspace_repo, member_repo).execute(
        GetCurrentWorkspaceInput(workspace_id=workspace.id, user_id=user_id)
    )

    assert output.workspace is workspace
    assert output.role == "EDITOR"


@pytest.mark.unit
async def test_no_or_deleted_workspace_is_not_found() -> None:
    """A token without a workspace, or a soft-deleted workspace, is a 404."""
    workspace, workspace_repo, member_repo, user_id = _setup()
    uc = GetCurrentWorkspaceUseCase(workspace_repo, member_repo)

    with pytest.raises(WorkspaceNotFoundError):
        await uc.execute(GetCurrentWorkspaceInput(workspace_id=None, user_id=user_id))

    workspace.schedule_deletion()
    with pytest.raises(WorkspaceNotFoundError):
        await uc.execute(GetCurrentWorkspaceInput(workspace_id=workspace.id, user_id=user_id))


@pytest.mark.unit
@pytest.mark.parametrize("tz", ["Not/AZone", ""])
async def test_create_rejects_invalid_timezone(tz: str) -> None:
    """Create validates the timezone as given; an explicit empty one isn't turned into UTC."""
    workspace_repo, member_repo = AsyncMock(), AsyncMock()
    workspace_repo.get_by_slug.return_value = None

    with pytest.raises(InvalidWorkspaceSettingsError):
        await CreateWorkspaceUseCase(workspace_repo, member_repo).execute(
            CreateWorkspaceInput(owner_id=uuid4(), name="Acme", default_timezone=tz)
        )
    workspace_repo.save.assert_not_awaited()
