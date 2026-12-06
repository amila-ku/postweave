"""``preview_post`` tool — emits an A2UI ``PostPreview``."""

from __future__ import annotations

from typing import Any

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm


class PreviewPostTool(ToolPort):
    """Build a platform-accurate preview card for the current draft."""

    name = "preview_post"
    description = (
        "Mount a PostPreview card showing how the post will look on the given "
        "platform. Pass the content body and any media asset ids."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platform": {
                "type": "string",
                "description": "Single platform to preview (e.g. 'instagram').",
            },
            "content": {
                "type": "string",
                "description": "Post body text rendered into the preview.",
            },
            "media_asset_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "R2 asset ids referenced by the preview.",
            },
        },
        "required": ["platform", "content"],
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Build the ``PostPreview`` component."""
        platform = str(args.get("platform") or "")
        content = str(args.get("content") or "")
        media_asset_ids = [str(x) for x in (args.get("media_asset_ids") or [])]

        component_id = stable_component_id("post-preview")
        props: dict[str, Any] = {
            "platform": platform,
            "content": content,
            "media_asset_ids": media_asset_ids,
        }
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "PostPreview",
                "props": props,
            },
            tool_result_content=summarise_for_llm("PostPreview", props),
        )
