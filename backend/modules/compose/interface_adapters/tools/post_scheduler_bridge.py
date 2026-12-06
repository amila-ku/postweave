"""Bridge adapter from compose → posts module — Layer 3.

This is the only file in the compose module that imports from another
module. It implements :class:`PostSchedulerPort` so the rest of the
compose code can stay decoupled from `modules.posts`.

We deliberately import the posts use cases (Layer 2 → Layer 2) rather
than the posts ORM or repositories — those stay encapsulated inside
their owning module.
"""

from __future__ import annotations

from uuid import UUID

from core.telemetry import get_logger
from modules.posts.use_cases.create_post import (
    CreatePostInput,
    CreatePostUseCase,
)
from modules.posts.use_cases.schedule_post import (
    SchedulePostInput,
    SchedulePostUseCase,
)

from ...use_cases.ports import (
    PostSchedulerPort,
    SchedulePostBridgeInput,
    SchedulePostBridgeOutput,
)

logger = get_logger(__name__)


class PostsModulePostSchedulerBridge(PostSchedulerPort):
    """Concrete bridge to the posts module's create+schedule use cases.

    Args:
        create_post_uc: The posts module's create use case.
        schedule_post_uc: The posts module's schedule use case.
        channel_resolver: Async function that resolves a list of platform
            names to the corresponding workspace ``channel_id`` UUIDs. The
            compose module does not know about channels; the dependencies
            layer wires in a resolver backed by the workspaces/channels
            module.
    """

    def __init__(
        self,
        create_post_uc: CreatePostUseCase,
        schedule_post_uc: SchedulePostUseCase,
        channel_resolver: "ChannelResolver",
    ) -> None:
        """Wire the bridge with both use cases and a channel resolver."""
        self._create = create_post_uc
        self._schedule = schedule_post_uc
        self._resolver = channel_resolver

    async def create_and_schedule(
        self, input_dto: SchedulePostBridgeInput
    ) -> SchedulePostBridgeOutput:
        """Create a DRAFT post and immediately schedule it across platforms."""
        # Build per-platform content as the posts module expects.
        content_by_platform: dict[str, dict[str, object]] = {
            platform: {
                "text": input_dto.content,
                "media_asset_ids": list(input_dto.media_asset_ids),
            }
            for platform in input_dto.platforms
        }

        channel_ids = await self._resolver.resolve(
            workspace_id=input_dto.workspace_id,
            platforms=input_dto.platforms,
        )

        create_output = await self._create.execute(
            CreatePostInput(
                workspace_id=input_dto.workspace_id,
                created_by=input_dto.user_id,
                content=content_by_platform,
                target_channel_ids=channel_ids,
            )
        )

        schedule_output = await self._schedule.execute(
            SchedulePostInput(
                post_id=create_output.post_id,
                scheduled_at_utc=input_dto.scheduled_at,
                user_timezone="UTC",
                target_channel_ids=channel_ids,
            )
        )

        return SchedulePostBridgeOutput(
            post_ids=[str(create_output.post_id)],
            scheduled_at=schedule_output.scheduled_at_utc,
            platforms=list(input_dto.platforms),
        )


class ChannelResolver:
    """Minimal async resolver that maps platform names to channel ids.

    Implementations live alongside the bridge (here) rather than inside the
    use cases layer because they must reach into the channels module's
    repositories — a Layer-3 concern.

    The default implementation provided here is a no-op that returns an
    empty list; the real implementation is selected in
    `frameworks/dependencies.py` and may consult the channels module.
    """

    async def resolve(self, *, workspace_id: UUID, platforms: list[str]) -> list[UUID]:
        """Return channel UUIDs for the given platforms in this workspace."""
        # The default resolver returns an empty list — this will cause the
        # posts schedule use case to raise NoChannelsSelectedError which is
        # then surfaced as a tool error to the LLM. The DI layer overrides
        # this with a real implementation once the channels module exposes
        # its lookup API.
        logger.warning(
            "compose.bridge.channel_resolver.noop",
            workspace_id=str(workspace_id),
            platforms=platforms,
        )
        return []
