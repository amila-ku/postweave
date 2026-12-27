"""``render_post_composer`` tool — emits an A2UI ``PostComposer``."""

from __future__ import annotations

from typing import Any

from shared.platforms import PLATFORM_CHAR_LIMITS, SUPPORTED_PLATFORMS

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm


class RenderPostComposerTool(ToolPort):
    """Renders the multi-platform composer with draft, char counters, and time."""

    name = "render_post_composer"
    description = (
        "Mount the post composer card. Provide a list of target platforms and a "
        "draft body (string or per-platform dict). Optionally include a suggested "
        "ISO 8601 schedule time and per-platform character limits."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platforms": {
                "type": "array",
                "items": {"type": "string", "enum": list(SUPPORTED_PLATFORMS)},
                "description": "Platforms selected from PlatformPicker.",
            },
            "draft": {
                "description": (
                    "Either a single string (same text on every platform) or "
                    "an object keyed by platform name."
                ),
                "oneOf": [
                    {"type": "string"},
                    {"type": "object", "additionalProperties": {"type": "string"}},
                ],
            },
            "suggested_time": {
                "type": ["string", "null"],
                "description": "ISO 8601 timestamp suggested for publish.",
            },
            "char_limits": {
                "type": "object",
                "additionalProperties": {"type": "integer", "minimum": 1},
                "description": "Per-platform character limits.",
            },
        },
        "required": ["platforms", "draft"],
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Build the ``PostComposer`` component.

        The card (``PostComposer.tsx``) validates its props with Zod and is not
        shown if they fail, so the model's arguments are reshaped first:
        platform names are normalised (``"X"`` -> ``twitter``), a string draft
        is copied to every platform, entries for unselected platforms are
        dropped, given limits override the defaults, and a missing time is
        left out.
        """
        names = (_platform(raw) for raw in args.get("platforms") or [])
        platforms = list(dict.fromkeys(name for name in names if name))
        if not platforms:
            return ToolResult(
                tool_use_id="",
                tool_name=self.name,
                component=None,
                tool_result_content=(
                    "No supported platform given. Use one or more of: "
                    f"{', '.join(SUPPORTED_PLATFORMS)}."
                ),
                is_error=True,
            )

        draft = args.get("draft")
        if isinstance(draft, str):
            draft = dict.fromkeys(platforms, draft)
        default_limits = {p: PLATFORM_CHAR_LIMITS[p] for p in platforms}
        given_limits = _pick(args.get("char_limits"), platforms, int)
        props: dict[str, Any] = {
            "platforms": platforms,
            "draft": _pick(draft, platforms, str),
            "char_limits": default_limits | given_limits,
        }
        suggested_time = args.get("suggested_time")
        if isinstance(suggested_time, str) and suggested_time:
            props["suggested_time"] = suggested_time

        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": stable_component_id("post-composer"),
                "type": "PostComposer",
                "props": props,
            },
            tool_result_content=summarise_for_llm("PostComposer", props),
        )


_ALIASES = {"x": "twitter", "x/twitter": "twitter"}


def _platform(raw: Any) -> str | None:
    """Return the supported platform key for ``raw`` (``"X"`` -> ``twitter``), else None."""
    if not isinstance(raw, str):
        return None
    key = raw.strip().lower()
    key = _ALIASES.get(key, key)
    return key if key in SUPPORTED_PLATFORMS else None


def _pick[T](raw: Any, platforms: list[str], kind: type[T]) -> dict[str, T]:
    """Keep the entries of ``raw`` for ``platforms`` whose value is exactly a ``kind``.

    Keys are normalised like platform names. ``type(v) is kind`` also keeps
    booleans out of integer limits.
    """
    if not isinstance(raw, dict):
        return {}
    picked: dict[str, T] = {}
    for key, value in raw.items():
        platform = _platform(key)
        if platform in platforms and type(value) is kind:
            picked[platform] = value
    return picked
