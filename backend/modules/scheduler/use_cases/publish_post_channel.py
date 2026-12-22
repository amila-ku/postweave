"""PublishPostChannelUseCase — Layer 2.

The single ARQ-job-driven use case that publishes one ``post_channels`` row.
It loads the row, dispatches to the right :class:`ChannelPublisherPort`
via the factory, and persists the outcome on both the ``post_channels`` row
and the parent ``post`` (when all channels reach a terminal state).

On a rate-limit-style failure (``retry_after`` set on the result), the
``post_channel`` row gets ``next_retry_at = now + retry_after`` so the
scheduler poller knows when to retry. The ARQ runtime decides the actual
retry — this use case just records the hint.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from core.telemetry import get_logger
from modules.posts.entities.post import PostStatus
from modules.posts.entities.post_channel import PostChannelStatus
from modules.posts.use_cases.ports import PostChannelRepository, PostRepository

from .ports import (
    ChannelPlatformLookupPort,
    ChannelPublisherFactoryPort,
    PublishResult,
)

logger = get_logger(__name__)


@dataclass
class PublishPostChannelInput:
    """Input DTO for :class:`PublishPostChannelUseCase`."""

    post_channel_id: UUID


@dataclass
class PublishPostChannelOutput:
    """Output DTO returned by :class:`PublishPostChannelUseCase`."""

    post_channel_id: UUID
    status: PostChannelStatus
    success: bool
    retry_after: int | None
    error: str | None


class PublishPostChannelUseCase:
    """Publish a single ``post_channels`` row through the right platform gateway."""

    def __init__(
        self,
        post_repo: PostRepository,
        post_channel_repo: PostChannelRepository,
        publisher_factory: ChannelPublisherFactoryPort,
        platform_lookup: ChannelPlatformLookupPort,
    ) -> None:
        """Wire the use case with its persistence + dispatch ports.

        Args:
            post_repo: Read/write port for :class:`Post`.
            post_channel_repo: Read/write port for :class:`PostChannel`.
            publisher_factory: Resolves ``(platform, provider)`` to a publisher.
            platform_lookup: Resolves a channel id to its platform + provider.
        """
        self._post_repo = post_repo
        self._post_channel_repo = post_channel_repo
        self._publisher_factory = publisher_factory
        self._platform_lookup = platform_lookup

    async def execute(self, input_dto: PublishPostChannelInput) -> PublishPostChannelOutput:
        """Publish the post-channel row, persist outcome, return projection.

        The use case is intentionally tolerant: any unexpected exception
        raised by the publisher is captured as a terminal failure on the
        row (status=FAILED, last_error set, no retry hint).
        """
        post_channel = await self._post_channel_repo.get_by_id(input_dto.post_channel_id)
        if post_channel is None:
            logger.warning(
                "scheduler.publish.post_channel_missing",
                post_channel_id=str(input_dto.post_channel_id),
            )
            return PublishPostChannelOutput(
                post_channel_id=input_dto.post_channel_id,
                status=PostChannelStatus.FAILED,
                success=False,
                retry_after=None,
                error="post_channel not found",
            )

        if post_channel.status == PostChannelStatus.PUBLISHED:
            # Idempotent: someone already finished this row.
            return PublishPostChannelOutput(
                post_channel_id=post_channel.id,
                status=post_channel.status,
                success=True,
                retry_after=None,
                error=None,
            )

        route = await self._platform_lookup.get_route(post_channel.channel_id)
        if route is None:
            error = f"channel {post_channel.channel_id} not found"
            post_channel.mark_attempt(error=error)
            await self._post_channel_repo.save(post_channel)
            await self._maybe_finalize_post(post_channel.post_id)
            return PublishPostChannelOutput(
                post_channel_id=post_channel.id,
                status=post_channel.status,
                success=False,
                retry_after=None,
                error=error,
            )

        # Mark in-flight before calling out so concurrent re-deliveries see PUBLISHING.
        post_channel.mark_attempt(error=None)
        await self._post_channel_repo.save(post_channel)

        platform = route.platform
        try:
            # ADR-016: dispatch on the channel's stored provider, not just the
            # platform, so direct and provider-managed channels can coexist.
            publisher = self._publisher_factory.get(platform, provider=route.provider)
            result: PublishResult = await publisher.publish_post_channel(post_channel.id)
        except Exception as exc:  # noqa: BLE001 — funnel all failures into a terminal record
            logger.exception(
                "scheduler.publish.unexpected_failure",
                post_channel_id=str(post_channel.id),
                platform=platform,
                error=str(exc),
            )
            post_channel.mark_attempt(error=str(exc))
            await self._post_channel_repo.save(post_channel)
            await self._maybe_finalize_post(post_channel.post_id)
            return PublishPostChannelOutput(
                post_channel_id=post_channel.id,
                status=post_channel.status,
                success=False,
                retry_after=None,
                error=str(exc),
            )

        # Persist the provider's post id on every outcome (success, failure,
        # timeout) so webhook reconciliation can find this row later. The
        # entity was loaded before the gateway ran, so without this the
        # ``merge`` in ``save`` would overwrite the id the gateway flushed.
        provider_post_id = getattr(result, "provider_post_id", None)
        if provider_post_id:
            post_channel.provider_post_id = provider_post_id

        if result.success and result.platform_post_id:
            post_channel.mark_published(result.platform_post_id, result.platform_url)
            await self._post_channel_repo.save(post_channel)
            await self._maybe_finalize_post(post_channel.post_id)
            return PublishPostChannelOutput(
                post_channel_id=post_channel.id,
                status=post_channel.status,
                success=True,
                retry_after=None,
                error=None,
            )

        # Failure path — retriable if a retry_after hint was provided.
        retry_at: datetime | None = None
        if result.retry_after is not None and result.retry_after > 0:
            retry_at = datetime.now(UTC) + timedelta(seconds=result.retry_after)
        post_channel.mark_attempt(
            error=result.error or "publisher reported failure",
            retry_at=retry_at,
        )
        await self._post_channel_repo.save(post_channel)
        await self._maybe_finalize_post(post_channel.post_id)

        return PublishPostChannelOutput(
            post_channel_id=post_channel.id,
            status=post_channel.status,
            success=False,
            retry_after=result.retry_after,
            error=result.error,
        )

    async def _maybe_finalize_post(self, post_id: UUID) -> None:
        """Transition the parent ``Post`` once every fan-out row is terminal.

        Terminal means PUBLISHED or FAILED. If all are PUBLISHED, the post
        becomes PUBLISHED. If at least one is FAILED, the post becomes
        FAILED. If any row is still PENDING / PUBLISHING (or schedulable for
        retry), the post stays in PUBLISHING.
        """
        post = await self._post_repo.get_by_id(post_id)
        if post is None or post.status not in (
            PostStatus.PUBLISHING,
            PostStatus.SCHEDULED,
        ):
            return

        channels = await self._post_channel_repo.list_by_post(post_id)
        if not channels:
            return

        statuses = {c.status for c in channels}
        terminal = {PostChannelStatus.PUBLISHED, PostChannelStatus.FAILED}
        if not statuses.issubset(terminal):
            return

        # ``post.status`` is already PUBLISHING (set by the poller) — call the
        # entity transition directly. Guard against unexpected races (e.g. the
        # post was un-published manually) by catching the assertion.
        try:
            if PostChannelStatus.FAILED in statuses:
                post.mark_failed()
            else:
                post.mark_published()
        except Exception:  # noqa: BLE001 — fall through, nothing to persist
            return
        await self._post_repo.save(post)
