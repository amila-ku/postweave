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
                "items": {"type": "string"},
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

        The model may send ``draft`` as one string or a per-platform dict, and
        ``suggested_time`` as null. The card's schema (``PostComposer.tsx``)
        takes a per-platform dict and an absent-or-string time, so normalise
        here: the frontend refuses to render props that fail validation.
        """
        platforms = [p for p in args.get("platforms") or [] if p in SUPPORTED_PLATFORMS]
        draft = _per_platform_draft(args.get("draft"), platforms)
        suggested_time = args.get("suggested_time")
        raw_limits = args.get("char_limits")
        char_limits = (
            {
                p: v
                for p, v in raw_limits.items()
                if p in SUPPORTED_PLATFORMS and isinstance(v, int) and not isinstance(v, bool)
            }
            if isinstance(raw_limits, dict) and raw_limits
            else {p: PLATFORM_CHAR_LIMITS[p] for p in platforms}
        )

        component_id = stable_component_id("post-composer")
        props: dict[str, Any] = {
            "platforms": platforms,
            "draft": draft,
            "char_limits": char_limits,
        }
        if isinstance(suggested_time, str) and suggested_time:
            props["suggested_time"] = suggested_time
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "PostComposer",
                "props": props,
            },
            tool_result_content=summarise_for_llm("PostComposer", props),
        )


def _per_platform_draft(draft: Any, platforms: list[str]) -> dict[str, str]:
    """Return ``draft`` as ``{platform: text}`` for the selected platforms.

    A string is copied to every platform; a dict keeps only supported
    platforms with string text; anything else becomes an empty draft.
    """
    if isinstance(draft, str):
        return dict.fromkeys(platforms, draft)
    if isinstance(draft, dict):
        return {p: t for p, t in draft.items() if p in SUPPORTED_PLATFORMS and isinstance(t, str)}
    return {}
