"""``render_platform_picker`` tool — emits an A2UI ``PlatformPicker``."""

from __future__ import annotations

from typing import Any

from shared.platforms import SUPPORTED_PLATFORMS

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm

_SUPPORTED = list(SUPPORTED_PLATFORMS)


class RenderPlatformPickerTool(ToolPort):
    """Renders the multi-select chip card for picking target platforms."""

    name = "render_platform_picker"
    description = (
        "Mount a multi-select platform picker card so the user can choose which "
        "social channels to publish to. Call this first, before drafting."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "available": {
                "type": "array",
                "items": {"type": "string", "enum": _SUPPORTED},
                "description": "Platforms the user is allowed to choose from.",
            },
            "selected": {
                "type": "array",
                "items": {"type": "string", "enum": _SUPPORTED},
                "description": "Platforms pre-selected by the agent (subset of available).",
            },
        },
        "required": ["available"],
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Build the ``PlatformPicker`` component."""
        available = [p for p in (args.get("available") or []) if p in _SUPPORTED]
        if not available:
            available = list(_SUPPORTED)
        selected_raw = args.get("selected") or []
        selected = [p for p in selected_raw if p in available]

        component_id = stable_component_id("platform-picker")
        props: dict[str, Any] = {
            "available": available,
            "selected": selected,
        }
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "PlatformPicker",
                "props": props,
            },
            tool_result_content=summarise_for_llm("PlatformPicker", props),
        )
