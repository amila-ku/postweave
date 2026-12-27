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


# ---------------------------------------------------------------------------
# MediaPicker selection tracking
# ---------------------------------------------------------------------------


def _asset(asset_id: str) -> dict[str, str]:
    return {
        "id": asset_id,
        "cdn_url": f"https://cdn.example.invalid/{asset_id}",
        "mime_type": "image/png",
    }


async def _media_session(
    selected: list[str],
) -> tuple[HandleComponentEventUseCase, FakeRepo, ComposeSession]:
    user_id, workspace_id = uuid4(), uuid4()
    session = ComposeSession(id="sess", user_id=user_id, workspace_id=workspace_id)
    session.mount_component(
        "mp-1", "MediaPicker", {"assets": [_asset("pre")], "selected_ids": list(selected)}
    )
    repo = FakeRepo()
    await repo.save(session)
    return HandleComponentEventUseCase(repo), repo, session


async def _send(
    uc: HandleComponentEventUseCase, session: ComposeSession, event: str, payload: dict
) -> None:
    await uc.execute(
        HandleComponentEventInput(
            user_id=session.user_id,
            workspace_id=session.workspace_id,
            session_id=session.id,
            component_id="mp-1",
            event=event,
            payload=payload,
        )
    )


def _props(repo: FakeRepo) -> dict:
    return repo.store["sess"].mounted_components["mp-1"]["props"]


@pytest.mark.asyncio
async def test_every_upload_is_added_to_the_selection() -> None:
    uc, repo, session = await _media_session([])
    for asset_id in ("a", "b", "c"):
        await _send(uc, session, "media_uploaded", _asset(asset_id))
    props = _props(repo)
    assert props["selected_ids"] == ["a", "b", "c"]
    assert [a["id"] for a in props["assets"]] == ["c", "b", "a", "pre"]
    assert "id" not in props and "cdn_url" not in props  # asset fields not merged into props


@pytest.mark.asyncio
async def test_deselecting_an_upload_removes_it() -> None:
    uc, repo, session = await _media_session([])
    await _send(uc, session, "media_uploaded", _asset("a"))
    await _send(uc, session, "media_uploaded", _asset("b"))
    await _send(uc, session, "media_selected", {"ids": ["b"]})
    assert _props(repo)["selected_ids"] == ["b"]


@pytest.mark.asyncio
async def test_deselecting_everything_leaves_nothing_selected() -> None:
    uc, repo, session = await _media_session(["pre"])
    await _send(uc, session, "media_selected", {"ids": []})
    assert _props(repo)["selected_ids"] == []


@pytest.mark.asyncio
async def test_malformed_media_payloads_keep_the_selection() -> None:
    uc, repo, session = await _media_session(["pre"])
    await _send(uc, session, "media_selected", {"ids": "pre"})
    await _send(uc, session, "media_uploaded", {"cdn_url": "no id"})
    assert _props(repo)["selected_ids"] == ["pre"]


@pytest.mark.asyncio
async def test_other_components_still_merge_payload() -> None:
    user_id, workspace_id = uuid4(), uuid4()
    session = ComposeSession(id="sess", user_id=user_id, workspace_id=workspace_id)
    session.mount_component("pp-1", "PlatformPicker", {"available": ["twitter"], "selected": []})
    repo = FakeRepo()
    await repo.save(session)
    await HandleComponentEventUseCase(repo).execute(
        HandleComponentEventInput(
            user_id=user_id,
            workspace_id=workspace_id,
            session_id="sess",
            component_id="pp-1",
            event="platform_selected",
            payload={"selected": ["twitter"]},
        )
    )
    assert repo.store["sess"].mounted_components["pp-1"]["props"] == {
        "available": ["twitter"],
        "selected": ["twitter"],
    }


@pytest.mark.asyncio
async def test_event_for_a_component_not_yet_saved_is_ignored_not_crashed() -> None:
    """A card can emit while its turn is still running, before the session is saved.

    The unknown-component warning used to pass ``event=`` to structlog, which
    collides with its message parameter and turned this into a 500.
    """
    user_id, workspace_id = uuid4(), uuid4()
    session = ComposeSession(id="sess", user_id=user_id, workspace_id=workspace_id)
    repo = FakeRepo()
    await repo.save(session)
    out = await HandleComponentEventUseCase(repo).execute(
        HandleComponentEventInput(
            user_id=user_id,
            workspace_id=workspace_id,
            session_id="sess",
            component_id="post-composer-new",
            event="composer_updated",
            payload={"draft": {"instagram": "hi"}},
        )
    )
    assert out.accepted is False
    assert out.follow_up_message is None


@pytest.mark.asyncio
async def test_unknown_component_event_does_not_save_the_session() -> None:
    """Saving an unchanged session could overwrite a concurrent turn's save."""
    user_id, workspace_id = uuid4(), uuid4()
    session = ComposeSession(id="sess", user_id=user_id, workspace_id=workspace_id)
    repo = FakeRepo()
    repo.store[session.id] = session
    await HandleComponentEventUseCase(repo).execute(
        HandleComponentEventInput(
            user_id=user_id,
            workspace_id=workspace_id,
            session_id="sess",
            component_id="not-mounted",
            event="composer_updated",
            payload={},
        )
    )
    assert repo.saves == []


@pytest.mark.asyncio
async def test_picked_time_slot_becomes_the_latest_composer_time() -> None:
    """Otherwise the composer's older time would win when the agent schedules."""
    user_id, workspace_id = uuid4(), uuid4()
    session = ComposeSession(id="sess", user_id=user_id, workspace_id=workspace_id)
    session.mount_component("pc-old", "PostComposer", {"platforms": ["twitter"]})
    session.mount_component(
        "pc-1", "PostComposer", {"platforms": ["instagram"], "scheduled_at": "2026-12-28T09:00"}
    )
    session.mount_component("ts-1", "TimeSlotSuggestion", {"slots": []})
    repo = FakeRepo()
    repo.store[session.id] = session
    await HandleComponentEventUseCase(repo).execute(
        HandleComponentEventInput(
            user_id=user_id,
            workspace_id=workspace_id,
            session_id="sess",
            component_id="ts-1",
            event="time_slot_selected",
            payload={"iso": "2026-12-29T04:30:00+00:00"},
        )
    )
    saved = repo.store["sess"].mounted_components
    assert saved["pc-1"]["props"]["scheduled_at"] == "2026-12-29T04:30:00+00:00"
    assert "scheduled_at" not in saved["pc-old"]["props"]
