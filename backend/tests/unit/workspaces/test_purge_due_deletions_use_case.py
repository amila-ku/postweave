"""Unit tests for :class:`PurgeDueDeletionsUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.workspaces.entities.workspace import Workspace
from modules.workspaces.use_cases.ports import (
    WorkspaceMemberRepository,
    WorkspaceRepository,
)
from modules.workspaces.use_cases.purge_due_deletions import (
    PurgeDueDeletionsInput,
    PurgeDueDeletionsUseCase,
)


def _due_workspace(when: datetime) -> Workspace:
    """Build a workspace whose ``deletion_scheduled_at`` is in the past."""
    return Workspace(
        id=uuid4(),
        name="To Purge",
        slug=f"to-purge-{uuid4().hex[:6]}",
        owner_id=uuid4(),
        created_at=when - timedelta(days=60),
        deleted_at=when - timedelta(days=30),
        deletion_scheduled_at=when,
    )


@pytest.mark.unit
async def test_purge_iterates_and_hard_deletes() -> None:
    """Every due workspace is hard-deleted; members removed first."""
    now = datetime.now(UTC)
    due = [_due_workspace(now - timedelta(seconds=1)) for _ in range(3)]

    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.list_due_for_hard_delete.return_value = due
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)

    use_case = PurgeDueDeletionsUseCase(workspace_repo, member_repo)
    output = await use_case.execute(PurgeDueDeletionsInput(now=now))

    assert output.purged_count == 3
    assert {wid for wid in output.purged_workspace_ids} == {w.id for w in due}
    assert workspace_repo.hard_delete.await_count == 3
    assert member_repo.delete_for_workspace.await_count == 3


@pytest.mark.unit
async def test_purge_no_due_workspaces_is_noop() -> None:
    """When nothing is due the use case writes nothing and returns 0."""
    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.list_due_for_hard_delete.return_value = []
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)

    use_case = PurgeDueDeletionsUseCase(workspace_repo, member_repo)
    output = await use_case.execute(PurgeDueDeletionsInput(now=datetime.now(UTC)))

    assert output.purged_count == 0
    workspace_repo.hard_delete.assert_not_awaited()
    member_repo.delete_for_workspace.assert_not_awaited()


@pytest.mark.unit
async def test_purge_defaults_now_when_omitted() -> None:
    """``now=None`` falls back to ``datetime.now(UTC)``."""
    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    workspace_repo.list_due_for_hard_delete.return_value = []
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)

    use_case = PurgeDueDeletionsUseCase(workspace_repo, member_repo)
    await use_case.execute()  # default input

    workspace_repo.list_due_for_hard_delete.assert_awaited_once()
    kwargs = workspace_repo.list_due_for_hard_delete.await_args.kwargs
    assert kwargs["now"].tzinfo is UTC
