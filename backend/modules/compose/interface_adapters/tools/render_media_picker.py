"""``render_media_picker`` tool — emits an A2UI ``MediaPicker``.

The Phase 2 implementation returns an empty asset list with a friendly
``empty_message``. The real implementation (Phase 3) will query the media
module's R2-backed asset repository; the props shape here is the contract
that won't change.
"""

from __future__ import annotations

from typing import Any

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm


class RenderMediaPickerTool(ToolPort):
    """Renders the media-asset browser + dropzone card."""

    name = "render_media_picker"
    description = (
        "Mount a MediaPicker card so the user can attach images/video to the post. "
        "Validates type/size per platform on the client. Returns the user's R2 assets."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platforms": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Platforms the picked media must satisfy.",
            },
            "max_items": {
                "type": "integer",
                "minimum": 1,
                "default": 10,
                "description": "Maximum number of assets selectable in this picker.",
            },
        },
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Build the ``MediaPicker`` component (stub: empty asset list)."""
        platforms = [str(p) for p in (args.get("platforms") or [])]
        max_items = int(args.get("max_items") or 10)

        component_id = stable_component_id("media-picker")
        props: dict[str, Any] = {
            "platforms": platforms,
            "max_items": max_items,
            "assets": [],  # TODO(#compose-media): wire to media module repo.
            "empty_message": "No media yet — drop a file to upload.",
        }
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "MediaPicker",
                "props": props,
            },
            tool_result_content=summarise_for_llm("MediaPicker", props),
        )
