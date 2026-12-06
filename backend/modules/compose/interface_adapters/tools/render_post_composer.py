"""``render_post_composer`` tool — emits an A2UI ``PostComposer``."""

from __future__ import annotations

from typing import Any

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm

# Per-platform character limits. Stored here (not in the LLM context) so the
# model can request "the canonical limits" and we always emit the same map.
_CANONICAL_CHAR_LIMITS: dict[str, int] = {
    "instagram": 2200,
    "facebook": 63206,
    "tiktok": 2200,
    "twitter": 280,
}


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
        """Build the ``PostComposer`` component."""
        platforms = list(args.get("platforms") or [])
        draft = args.get("draft", "")
        suggested_time = args.get("suggested_time")
        char_limits = args.get("char_limits") or {
            p: _CANONICAL_CHAR_LIMITS[p] for p in platforms if p in _CANONICAL_CHAR_LIMITS
        }

        component_id = stable_component_id("post-composer")
        props: dict[str, Any] = {
            "platforms": platforms,
            "draft": draft,
            "suggested_time": suggested_time,
            "char_limits": char_limits,
        }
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
