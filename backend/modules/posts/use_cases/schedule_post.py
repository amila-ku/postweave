"""SchedulePostUseCase — Layer 2.

Transitions a DRAFT post to SCHEDULED, capturing UTC publish time + IANA
timezone (ADR-008), and fans out PENDING :class:`PostChannel` rows for
each target channel.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.exceptions import (
    NoChannelsSelectedError,
    PostNotFoundError,
)
from ..entities.post import PostStatus
from ..entities.post_channel import PostChannel, PostChannelStatus
from .ports import PostChannelRepository, PostRepository


@dataclass
class TikTokOptions:
    """Optional TikTok-specific publish settings (ADR-013).

    Surfaced from the composer UI when TikTok is among the targets.
    """

    disclosure_type: str | None = None  # "PAID_PARTNERSHIP" | "PROMOTIONAL" | None
    allow_comment: bool = True
    allow_duet: bool = False
    allow_stitch: bool = False


@dataclass
class SchedulePostInput:
    """Input DTO for :class:`SchedulePostUseCase`."""

    post_id: UUID
    scheduled_at_utc: datetime
    user_timezone: str
    target_channel_ids: list[UUID] = field(default_factory=list)
    tiktok_options: TikTokOptions | None = None
    tiktok_channel_ids: list[UUID] = field(default_factory=list)


@dataclass
class SchedulePostOutput:
    """Output DTO returned by :class:`SchedulePostUseCase`."""

    post_id: UUID
    status: PostStatus
    scheduled_at_utc: datetime
    user_timezone: str
    post_channel_ids: list[UUID]


class SchedulePostUseCase:
    """Schedule a draft post for publication at a future UTC time.

    On success: post status becomes SCHEDULED, one PENDING PostChannel
    row is persisted per target channel.
    """

    def __init__(
        self,
        post_repo: PostRepository,
        post_channel_repo: PostChannelRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._post_repo = post_repo
        self._post_channel_repo = post_channel_repo

    async def execute(self, input_dto: SchedulePostInput) -> SchedulePostOutput:
        """Schedule the post and create fan-out rows.

        Raises:
            PostNotFoundError: If the post does not exist or is deleted.
            PostNotDraftError: Bubbled from :meth:`Post.schedule`.
            ScheduledTimeInPastError: Bubbled from :meth:`Post.schedule`.
            EmptyContentError: Bubbled from :meth:`Post.schedule`.
            NoChannelsSelectedError: If no target channels are provided
                (neither in the input nor stored on the draft).
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")

        targets = list(input_dto.target_channel_ids)
        if not targets:
            stored_raw = post.content.get("_target_channel_ids", []) if post.content else []
            for raw in stored_raw:
                try:
                    targets.append(UUID(str(raw)))
                except (TypeError, ValueError):
                    continue
        if not targets:
            raise NoChannelsSelectedError(
                "At least one target channel is required to schedule a post"
            )

        # Update the stored target_channel_ids to mirror what we are
        # actually fanning out so a subsequent unschedule round-trips.
        new_content = dict(post.content or {})
        new_content["_target_channel_ids"] = [str(cid) for cid in targets]
        post.content = new_content

        post.schedule(input_dto.scheduled_at_utc, input_dto.user_timezone)
        await self._post_repo.save(post)

        tiktok_set = {cid for cid in input_dto.tiktok_channel_ids}
        opts = input_dto.tiktok_options
        post_channels: list[PostChannel] = []
        for channel_id in targets:
            pc = PostChannel(
                id=new_id(),
                post_id=post.id,
                channel_id=channel_id,
                status=PostChannelStatus.PENDING,
                scheduled_at_utc=post.scheduled_at_utc,
            )
            if opts is not None and channel_id in tiktok_set:
                pc.tiktok_disclosure_type = opts.disclosure_type
                pc.tiktok_allow_comment = opts.allow_comment
                pc.tiktok_allow_duet = opts.allow_duet
                pc.tiktok_allow_stitch = opts.allow_stitch
            post_channels.append(pc)

        await self._post_channel_repo.save_many(post_channels)

        assert post.scheduled_at_utc is not None  # for type narrowing
        return SchedulePostOutput(
            post_id=post.id,
            status=post.status,
            scheduled_at_utc=post.scheduled_at_utc,
            user_timezone=input_dto.user_timezone,
            post_channel_ids=[pc.id for pc in post_channels],
        )
