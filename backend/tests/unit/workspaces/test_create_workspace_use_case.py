"""Unit tests for :class:`CreateWorkspaceUseCase`."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.workspaces.entities.exceptions import SlugAlreadyExistsError
from modules.workspaces.entities.workspace import Workspace
from modules.workspaces.use_cases.create_workspace import (
    CreateWorkspaceInput,
    CreateWorkspaceUseCase,
)
from modules.workspaces.use_cases.ports import (
    WorkspaceMemberRepository,
    WorkspaceRepository,
)


def _build_repos(*, existing_slug: str | None = None) -> tuple[AsyncMock, AsyncMock]:
    """Return (workspace_repo, member_repo) mocks.

    If ``existing_slug`` is set, ``get_by_slug`` returns a fake row exactly
    once for that slug — letting tests force a slug collision.
    """
    workspace_repo = AsyncMock(spec=WorkspaceRepository)
    member_repo = AsyncMock(spec=WorkspaceMemberRepository)

    async def fake_get_by_slug(slug: str) -> Workspace | None:
        if existing_slug is not None and slug == existing_slug:
            return Workspace(
                id=uuid4(),
                name="taken",
                slug=existing_slug,
                owner_id=uuid4(),
                created_at=datetime.now(UTC),
            )
        return None

    workspace_repo.get_by_slug.side_effect = fake_get_by_slug
    return workspace_repo, member_repo


@pytest.mark.unit
async def test_create_workspace_happy_path() -> None:
    """A workspace plus an OWNER membership are persisted."""
    workspace_repo, member_repo = _build_repos()
    owner_id = uuid4()

    use_case = CreateWorkspaceUseCase(workspace_repo, member_repo)
    output = await use_case.execute(CreateWorkspaceInput(name="Acme Inc.", owner_id=owner_id))

    assert output.name == "Acme Inc."
    assert output.slug == "acme-inc"
    assert output.owner_id == owner_id
    workspace_repo.save.assert_awaited_once()
    member_repo.save.assert_awaited_once()
    member_arg = member_repo.save.await_args.args[0]
    assert member_arg.role == "OWNER"
    assert member_arg.user_id == owner_id


@pytest.mark.unit
async def test_create_workspace_collides_and_suffixes_slug() -> None:
    """A taken slug is retried with ``-2`` suffix."""
    workspace_repo, member_repo = _build_repos(existing_slug="acme")

    use_case = CreateWorkspaceUseCase(workspace_repo, member_repo)
    output = await use_case.execute(CreateWorkspaceInput(name="ACME", owner_id=uuid4()))

    assert output.slug == "acme-2"


@pytest.mark.unit
async def test_create_workspace_gives_up_after_max_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once every slug variant is taken the use case raises a domain error."""
    workspace_repo, member_repo = _build_repos()

    async def always_taken(slug: str) -> Workspace:
        return Workspace(
            id=uuid4(),
            name="taken",
            slug=slug,
            owner_id=uuid4(),
            created_at=datetime.now(UTC),
        )

    workspace_repo.get_by_slug.side_effect = always_taken

    use_case = CreateWorkspaceUseCase(workspace_repo, member_repo)
    monkeypatch.setattr(use_case, "_MAX_SLUG_ATTEMPTS", 3)

    with pytest.raises(SlugAlreadyExistsError):
        await use_case.execute(CreateWorkspaceInput(name="acme", owner_id=uuid4()))
    workspace_repo.save.assert_not_awaited()
    member_repo.save.assert_not_awaited()
