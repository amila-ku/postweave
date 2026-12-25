"""Unit tests for :class:`HandleComponentEventUseCase` ownership checks."""

from __future__ import annotations

from uuid import uuid4

import pytest

from modules.compose.entities.compose_session import ComposeSession
from modules.compose.entities.exceptions import SessionNotFoundError
from modules.compose.use_cases.handle_component_event import (
    HandleComponentEventInput,
    HandleComponentEventUseCase,
)

from .test_run_compose_turn_use_case import FakeRepo


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["other_user", "other_workspace"])
async def test_event_on_someone_elses_session_is_not_found(owner: str) -> None:
    """Events can't touch a session of another user, or of the same user's other workspace."""
    user_id, workspace_id, other = uuid4(), uuid4(), uuid4()
    session = ComposeSession(
        id="sess",
        user_id=other if owner == "other_user" else user_id,
        workspace_id=other if owner == "other_workspace" else workspace_id,
    )
    repo = FakeRepo()
    repo.store[session.id] = session

    with pytest.raises(SessionNotFoundError):
        await HandleComponentEventUseCase(repo).execute(
            HandleComponentEventInput(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id="sess",
                component_id="c1",
                event="platform_selected",
                payload={},
            )
        )
    assert repo.saves == []
