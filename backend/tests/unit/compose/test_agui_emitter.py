"""Unit tests for the AG-UI emitter helpers.

These are pure functions — no async, no mocks needed. They lock down the
JSON shapes the frontend ``AgUiEvent`` union expects.
"""

from __future__ import annotations

import pytest

from modules.compose.interface_adapters import agui_emitter as emit


@pytest.mark.unit
class TestRunLifecycleEvents:
    """Cover ``RUN_STARTED``, ``RUN_FINISHED`` and ``RUN_ERROR``."""

    def test_build_run_started_minimal(self) -> None:
        ev = emit.build_run_started("run-1")
        assert ev == {"type": "RUN_STARTED", "run_id": "run-1"}

    def test_build_run_started_with_session_id(self) -> None:
        ev = emit.build_run_started("run-1", session_id="sess-1")
        assert ev == {
            "type": "RUN_STARTED",
            "run_id": "run-1",
            "session_id": "sess-1",
        }

    def test_build_run_finished_minimal(self) -> None:
        assert emit.build_run_finished("run-2") == {
            "type": "RUN_FINISHED",
            "run_id": "run-2",
        }

    def test_build_run_finished_includes_session_id(self) -> None:
        ev = emit.build_run_finished("run-2", session_id="sess-2")
        assert ev["session_id"] == "sess-2"

    def test_build_run_error_minimal(self) -> None:
        ev = emit.build_run_error("Boom")
        assert ev == {"type": "RUN_ERROR", "message": "Boom"}

    def test_build_run_error_with_detail(self) -> None:
        ev = emit.build_run_error("Boom", detail="trace-id=xyz")
        assert ev == {
            "type": "RUN_ERROR",
            "message": "Boom",
            "detail": "trace-id=xyz",
        }

    def test_build_run_error_with_code(self) -> None:
        ev = emit.build_run_error("Gone", code=emit.SESSION_NOT_FOUND)
        assert ev == {"type": "RUN_ERROR", "message": "Gone", "code": "session_not_found"}


@pytest.mark.unit
class TestTextMessageContent:
    """Cover the streamed text delta events."""

    def test_minimal_text_delta(self) -> None:
        ev = emit.build_text_message_content("hello")
        assert ev == {"type": "TEXT_MESSAGE_CONTENT", "delta": "hello"}

    def test_text_delta_with_message_id(self) -> None:
        ev = emit.build_text_message_content("hi", message_id="m-1")
        assert ev == {
            "type": "TEXT_MESSAGE_CONTENT",
            "delta": "hi",
            "message_id": "m-1",
        }


@pytest.mark.unit
class TestToolCallEvents:
    """Cover the AG-UI tool-call event shapes."""

    def test_tool_call_start_matches_a2ui_payload(self) -> None:
        ev = emit.build_tool_call_start(
            component_id="platform-picker-01",
            type_="PlatformPicker",
            props={"available": ["instagram"], "selected": []},
        )
        assert ev["type"] == "TOOL_CALL_START"
        assert ev["payload"]["a2ui_version"] == "0.8"
        components = ev["payload"]["components"]
        assert len(components) == 1
        assert components[0] == {
            "id": "platform-picker-01",
            "type": "PlatformPicker",
            "props": {"available": ["instagram"], "selected": []},
        }

    def test_tool_call_end(self) -> None:
        ev = emit.build_tool_call_end("platform-picker-01")
        assert ev == {
            "type": "TOOL_CALL_END",
            "component_id": "platform-picker-01",
        }


@pytest.mark.unit
class TestStateEvents:
    """Cover ``STATE_SNAPSHOT`` and ``STATE_DELTA``."""

    def test_state_snapshot(self) -> None:
        ev = emit.build_state_snapshot("c1", {"draft": "hi"})
        assert ev == {
            "type": "STATE_SNAPSHOT",
            "component_id": "c1",
            "props": {"draft": "hi"},
        }

    def test_state_delta_is_json_patch(self) -> None:
        patch = [{"op": "replace", "path": "/draft", "value": "hi"}]
        ev = emit.build_state_delta("c1", patch)
        assert ev == {
            "type": "STATE_DELTA",
            "component_id": "c1",
            "patch": patch,
        }
