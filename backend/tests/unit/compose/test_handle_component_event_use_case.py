"""Unit tests for :class:`HandleComponentEventUseCase`.

Covers ownership checks, media selection tracking, unknown components, and
how time-slot picks and composer edits set the composer's time.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from modules.compose.entities.compose_session import ComposeSession
from modules.compose.entities.exceptions import SessionNotFoundError
from modules.compose.use_cases.handle_component_event import (
    HandleComponentEventInput,
    HandleComponentEventOutput,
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


# ---------------------------------------------------------------------------
# MediaPicker selection tracking
# ---------------------------------------------------------------------------


def _asset(asset_id: str) -> dict[str, str]:
    return {
        "id": asset_id,
        "cdn_url": f"https://cdn.example.invalid/{asset_id}",
        "mime_type": "image/png",
    }


def _setup(
    *components: tuple[str, str, dict[str, Any]],
) -> tuple[HandleComponentEventUseCase, FakeRepo, ComposeSession]:
    """Return a use case over a fresh session with ``components`` mounted.

    The session goes straight into the store (not ``save()``) so
    ``repo.saves`` only records saves made by the use case.
    """
    session = ComposeSession(id="sess", user_id=uuid4(), workspace_id=uuid4())
    for component_id, type_, props in components:
        session.mount_component(component_id, type_, props)
    repo = FakeRepo()
    repo.store[session.id] = session
    return HandleComponentEventUseCase(repo), repo, session


def _media_session(
    selected: list[str],
) -> tuple[HandleComponentEventUseCase, FakeRepo, ComposeSession]:
    return _setup(
        ("mp-1", "MediaPicker", {"assets": [_asset("pre")], "selected_ids": list(selected)})
    )


async def _send(
    uc: HandleComponentEventUseCase,
    session: ComposeSession,
    event: str,
    payload: dict[str, Any],
    component_id: str = "mp-1",
) -> HandleComponentEventOutput:
    return await uc.execute(
        HandleComponentEventInput(
            user_id=session.user_id,
            workspace_id=session.workspace_id,
            session_id=session.id,
            component_id=component_id,
            event=event,
            payload=payload,
        )
    )


def _props(repo: FakeRepo, component_id: str = "mp-1") -> dict[str, Any]:
    props: dict[str, Any] = repo.store["sess"].mounted_components[component_id]["props"]
    return props


@pytest.mark.asyncio
async def test_every_upload_is_added_to_the_selection() -> None:
    uc, repo, session = _media_session([])
    for asset_id in ("a", "b", "c"):
        await _send(uc, session, "media_uploaded", _asset(asset_id))
    props = _props(repo)
    assert props["selected_ids"] == ["a", "b", "c"]
    assert [a["id"] for a in props["assets"]] == ["c", "b", "a", "pre"]
    assert "id" not in props and "cdn_url" not in props  # asset fields not merged into props


@pytest.mark.asyncio
async def test_deselecting_an_upload_removes_it() -> None:
    uc, repo, session = _media_session([])
    await _send(uc, session, "media_uploaded", _asset("a"))
    await _send(uc, session, "media_uploaded", _asset("b"))
    await _send(uc, session, "media_selected", {"ids": ["b"]})
    assert _props(repo)["selected_ids"] == ["b"]


@pytest.mark.asyncio
async def test_deselecting_everything_leaves_nothing_selected() -> None:
    uc, repo, session = _media_session(["pre"])
    await _send(uc, session, "media_selected", {"ids": []})
    assert _props(repo)["selected_ids"] == []


@pytest.mark.asyncio
async def test_malformed_media_payloads_keep_the_selection() -> None:
    uc, repo, session = _media_session(["pre"])
    await _send(uc, session, "media_selected", {"ids": "pre"})
    await _send(uc, session, "media_uploaded", {"cdn_url": "no id"})
    assert _props(repo)["selected_ids"] == ["pre"]


@pytest.mark.asyncio
async def test_other_components_still_merge_payload() -> None:
    uc, repo, session = _setup(
        ("pp-1", "PlatformPicker", {"available": ["twitter"], "selected": []})
    )
    await _send(uc, session, "platform_selected", {"selected": ["twitter"]}, "pp-1")
    assert _props(repo, "pp-1") == {"available": ["twitter"], "selected": ["twitter"]}


# ---------------------------------------------------------------------------
# Unknown components
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_event_for_an_unknown_component_is_ignored_without_saving() -> None:
    """A card can emit while its turn is still running, before the session is saved.

    The warning used to pass ``event=`` to structlog, which collides with its
    message parameter and turned this into a 500. Nothing changed, so the
    session must not be saved either: that could overwrite a concurrent
    turn's save.
    """
    uc, repo, session = _setup()
    out = await _send(uc, session, "composer_updated", {"drafts": {}}, "not-mounted")
    assert out.accepted is False
    assert out.follow_up_message is None
    assert repo.saves == []


# ---------------------------------------------------------------------------
# Composer time: time-slot picks and composer edits
# ---------------------------------------------------------------------------


def _composer_and_slots() -> tuple[HandleComponentEventUseCase, FakeRepo, ComposeSession]:
    return _setup(
        ("pc-old", "PostComposer", {"platforms": ["twitter"]}),
        ("pc-1", "PostComposer", {"platforms": ["instagram"], "scheduled_at": "2026-12-28T09:00"}),
        ("ts-1", "TimeSlotSuggestion", {"slots": []}),
    )


@pytest.mark.asyncio
async def test_picked_time_slot_becomes_the_latest_composer_time() -> None:
    """Otherwise the composer's older time would win when the agent schedules."""
    uc, repo, session = _composer_and_slots()
    await _send(uc, session, "time_slot_selected", {"iso": "2026-12-29T04:30:00+00:00"}, "ts-1")
    assert _props(repo, "pc-1")["scheduled_at"] == "2026-12-29T04:30:00+00:00"
    assert "scheduled_at" not in _props(repo, "pc-old")


@pytest.mark.asyncio
async def test_text_edit_after_a_slot_pick_keeps_the_slot_time() -> None:
    """The card omits ``scheduled_at`` unless its time field changed."""
    uc, repo, session = _composer_and_slots()
    await _send(uc, session, "time_slot_selected", {"iso": "2026-12-29T04:30:00+00:00"}, "ts-1")
    await _send(uc, session, "composer_updated", {"drafts": {"instagram": "fixed"}}, "pc-1")
    assert _props(repo, "pc-1")["scheduled_at"] == "2026-12-29T04:30:00+00:00"
    assert _props(repo, "pc-1")["drafts"] == {"instagram": "fixed"}


@pytest.mark.asyncio
async def test_time_edit_after_a_slot_pick_replaces_it() -> None:
    uc, repo, session = _composer_and_slots()
    await _send(uc, session, "time_slot_selected", {"iso": "2026-12-29T04:30:00+00:00"}, "ts-1")
    await _send(uc, session, "composer_updated", {"drafts": {}, "scheduled_at": None}, "pc-1")
    assert _props(repo, "pc-1")["scheduled_at"] is None
