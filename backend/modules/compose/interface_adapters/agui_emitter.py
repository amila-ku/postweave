"""Build AG-UI event dicts that match the frontend `AgUiEvent` union exactly.

Reference: `frontend/src/types/a2ui.ts`. Every shape returned here is a
plain `dict` ready to be JSON-serialised inside an SSE `data:` line.

These are pure functions — easy to unit test, no I/O.
"""

from __future__ import annotations

from typing import Any

A2UI_VERSION = "0.8"


def build_run_started(run_id: str, *, session_id: str | None = None) -> dict[str, Any]:
    """`RUN_STARTED` — show typing indicator."""
    event: dict[str, Any] = {"type": "RUN_STARTED", "run_id": run_id}
    if session_id is not None:
        # Non-spec extension: lets the frontend learn its new session_id
        # on the very first turn without parsing a second event.
        event["session_id"] = session_id
    return event


def build_run_finished(run_id: str, *, session_id: str | None = None) -> dict[str, Any]:
    """`RUN_FINISHED` — hide typing indicator, re-enable input."""
    event: dict[str, Any] = {"type": "RUN_FINISHED", "run_id": run_id}
    if session_id is not None:
        event["session_id"] = session_id
    return event


SESSION_NOT_FOUND = "session_not_found"
TURN_IN_PROGRESS = "turn_in_progress"


def build_run_error(
    message: str, *, detail: str | None = None, code: str | None = None
) -> dict[str, Any]:
    """`RUN_ERROR` — surface a fatal error to the chat surface.

    ``code`` (non-spec extension) is a machine-readable reason the client
    can act on, e.g. :data:`SESSION_NOT_FOUND` → start a new session.
    """
    event: dict[str, Any] = {"type": "RUN_ERROR", "message": message}
    if detail is not None:
        event["detail"] = detail
    if code is not None:
        event["code"] = code
    return event


def build_text_message_content(delta: str, *, message_id: str | None = None) -> dict[str, Any]:
    """`TEXT_MESSAGE_CONTENT` — stream a chunk of assistant text."""
    event: dict[str, Any] = {"type": "TEXT_MESSAGE_CONTENT", "delta": delta}
    if message_id is not None:
        event["message_id"] = message_id
    return event


def build_tool_call_start(
    *, component_id: str, type_: str, props: dict[str, Any]
) -> dict[str, Any]:
    """`TOOL_CALL_START` — mount an A2UI component inline.

    The `payload` shape mirrors `A2UiPayload` from `a2ui.ts`.
    """
    return {
        "type": "TOOL_CALL_START",
        "payload": {
            "a2ui_version": A2UI_VERSION,
            "components": [
                {"id": component_id, "type": type_, "props": props},
            ],
        },
    }


def build_tool_call_end(component_id: str) -> dict[str, Any]:
    """`TOOL_CALL_END` — component is fully hydrated."""
    return {"type": "TOOL_CALL_END", "component_id": component_id}


def build_state_snapshot(component_id: str, props: dict[str, Any]) -> dict[str, Any]:
    """`STATE_SNAPSHOT` — replace a mounted component's props wholesale."""
    return {"type": "STATE_SNAPSHOT", "component_id": component_id, "props": props}


def build_state_delta(component_id: str, patch: list[dict[str, Any]]) -> dict[str, Any]:
    """`STATE_DELTA` — apply an RFC 6902 JSON Patch to a component."""
    return {"type": "STATE_DELTA", "component_id": component_id, "patch": patch}
