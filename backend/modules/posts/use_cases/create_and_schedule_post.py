"""CreateAndSchedulePostUseCase — Layer 2.

Creates a post and schedules it in one transaction: choose the accounts,
check text and media against each platform's rules, create the draft,
schedule it, attach media. Either all of it is saved or none of it is.

A caller that may repeat itself (the compose agent) passes an
``idempotency_scope``; an identical request in that scope returns the post
already created instead of making a second one.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from core.exceptions import ValidationError
from core.telemetry import get_logger, get_meter, get_tracer
from shared.timezones import resolve_zone

from ..entities.channel_targeting import TargetChannel, resolve_targets
from ..entities.exceptions import DuplicateRequestInProgressError
from ..entities.post import Post, PostStatus
from ..entities.publish_rules import (
    build_platform_texts,
    check_media,
    check_media_required,
    dedupe_ids,
    normalize_platforms,
)
from .create_post import CreatePostInput, CreatePostUseCase
from .ports import (
    IdempotencyStore,
    PostingTx,
    PostingUnitOfWork,
    StoredScheduleResult,
)
from .schedule_post import SchedulePostInput, SchedulePostUseCase

logger = get_logger(__name__)
_tracer = get_tracer(__name__)
_scheduled_counter = get_meter(__name__).create_counter(
    "posts.scheduled",
    unit="1",
    description="Posts moved to SCHEDULED, by source.",
)


@dataclass
class CreateAndSchedulePostInput:
    """Input DTO for :class:`CreateAndSchedulePostUseCase`.

    Attributes:
        workspace_id: The caller's workspace — from the authenticated token only.
        created_by: The caller's user id.
        platforms: Requested platforms (normalized and checked here).
        text: Default text for every platform.
        scheduled_at: When to publish; must be timezone-aware.
        platform_overrides: Per-platform text replacing ``text``.
        channel_ids: Accounts the user explicitly chose.
        media_ids: Media to attach, in display order.
        user_timezone: IANA zone to record; ``None`` uses the workspace default.
        idempotency_scope: Repeat-protection scope (compose passes its session
            id); ``None`` turns repeat protection off.
        source: Label for the ``posts.scheduled`` metric.
    """

    workspace_id: UUID
    created_by: UUID
    platforms: list[str]
    text: str
    scheduled_at: datetime
    platform_overrides: dict[str, str] = field(default_factory=dict)
    channel_ids: list[UUID] = field(default_factory=list)
    media_ids: list[UUID] = field(default_factory=list)
    user_timezone: str | None = None
    idempotency_scope: str | None = None
    source: str = "api"


@dataclass
class CreateAndSchedulePostOutput:
    """Output DTO returned by :class:`CreateAndSchedulePostUseCase`."""

    post_id: UUID
    scheduled_at_utc: datetime
    user_timezone: str
    platforms: list[str]
    channels: list[TargetChannel]
    replayed: bool = False


@dataclass(frozen=True)
class _Draft:
    """The request after the checks that need no database."""

    platforms: list[str]
    texts: dict[str, str]
    media_ids: list[UUID]
    scheduled_at_utc: datetime


class CreateAndSchedulePostUseCase:
    """Create and schedule a post atomically, with optional repeat protection."""

    def __init__(self, uow: PostingUnitOfWork, idempotency: IdempotencyStore) -> None:
        """Wire the use case with its transaction factory and idempotency store."""
        self._uow = uow
        self._idempotency = idempotency

    async def execute(self, input_dto: CreateAndSchedulePostInput) -> CreateAndSchedulePostOutput:
        """Create, schedule and attach media, or change nothing.

        Raises:
            UnsupportedPlatformError, EmptyContentError, ContentTooLongError:
                Text or platform problems.
            ChannelResolutionError: Accounts missing, ambiguous or needing reconnect.
            MediaNotAttachableError: Media missing, foreign, not ready, or required.
            ScheduledTimeInPastError: The time is not in the future.
            DuplicateRequestInProgressError: An identical request is still running.
            ValidationError: ``scheduled_at`` has no timezone.
        """
        with _tracer.start_as_current_span("posts.create_and_schedule") as span:
            span.set_attribute("workspace_id", str(input_dto.workspace_id))
            span.set_attribute("source", input_dto.source)
            draft = _validate(input_dto)
            span.set_attribute("platforms", ",".join(draft.platforms))

            # (key, token) once this call owns an idempotency key.
            claim: tuple[str, str] | None = None
            try:
                async with self._uow.begin() as tx:
                    channels = await tx.channels.list_for_workspace(input_dto.workspace_id)
                    targets = resolve_targets(draft.platforms, channels, input_dto.channel_ids)
                    existing = None
                    if input_dto.idempotency_scope is not None:
                        key = _idempotency_key(input_dto, draft, targets)
                        reserved = await self._reserve(key, tx, input_dto.workspace_id)
                        if isinstance(reserved, Post):
                            existing = reserved
                        else:
                            claim = (key, reserved)
                    if existing is not None:
                        output = _replayed(existing, draft, targets)
                    else:
                        output = await _create_and_schedule(tx, input_dto, draft, targets)
                # Leaving the block committed the transaction.
            except BaseException:
                # Also on cancellation: free the key so a retry isn't blocked.
                if claim is not None:
                    await self._idempotency.release(*claim)
                raise

            span.set_attribute("replayed", output.replayed)
            span.set_attribute("post_id", str(output.post_id))
            if output.replayed:
                return output
            if claim is not None:
                await self._complete(claim, output.post_id, input_dto)
            _scheduled_counter.add(1, {"source": input_dto.source})
            logger.info(
                "posts.create_and_schedule.scheduled",
                post_id=str(output.post_id),
                workspace_id=str(input_dto.workspace_id),
                user_id=str(input_dto.created_by),
                platforms=draft.platforms,
                source=input_dto.source,
            )
            return output

    async def _reserve(self, key: str, tx: PostingTx, workspace_id: UUID) -> Post | str:
        """Return the post an identical request already made, or claim ``key``.

        A stored result whose post is gone, unscheduled or in another workspace
        is dropped and the key claimed afresh.

        Returns:
            The existing post, or this call's claim token.

        Raises:
            DuplicateRequestInProgressError: Another call holds the key.
        """
        reservation = await self._idempotency.reserve(key)
        if reservation.existing is not None:
            post = await tx.posts.get_by_id(reservation.existing.post_id)
            if (
                post is not None
                and post.workspace_id == workspace_id
                and post.status != PostStatus.DRAFT
                and post.scheduled_at_utc is not None
            ):
                return post
            await self._idempotency.forget(key, reservation.existing.post_id)
            reservation = await self._idempotency.reserve(key)
        if reservation.token is None:
            raise DuplicateRequestInProgressError(
                "This post is already being scheduled. Check the queue before trying again."
            )
        return reservation.token

    async def _complete(
        self, claim: tuple[str, str], post_id: UUID, input_dto: CreateAndSchedulePostInput
    ) -> None:
        """Record the new post under its key; a failure here is logged, not raised."""
        key, token = claim
        try:
            await self._idempotency.complete(key, token, StoredScheduleResult(post_id=post_id))
        except Exception:  # noqa: BLE001 — the post is saved; don't report failure
            # Until the pending key expires, an identical retry is refused; after
            # that, one could create a duplicate of this post.
            logger.exception(
                "posts.create_and_schedule.idempotency_complete_failed",
                post_id=str(post_id),
                workspace_id=str(input_dto.workspace_id),
                user_id=str(input_dto.created_by),
            )


def _validate(input_dto: CreateAndSchedulePostInput) -> _Draft:
    """Run the checks that need no database and normalize the request.

    Raises:
        UnsupportedPlatformError, EmptyContentError, ContentTooLongError,
        MediaNotAttachableError: From the publishing rules.
        ValidationError: ``scheduled_at`` has no timezone.
    """
    platforms = normalize_platforms(input_dto.platforms)
    texts = build_platform_texts(platforms, input_dto.text, input_dto.platform_overrides)
    media_ids = dedupe_ids(input_dto.media_ids)
    check_media_required(platforms, media_ids)
    if input_dto.scheduled_at.tzinfo is None:
        raise ValidationError("The scheduled time must include a timezone offset.")
    return _Draft(platforms, texts, media_ids, input_dto.scheduled_at.astimezone(UTC))


def _replayed(
    post: Post, draft: _Draft, targets: list[TargetChannel]
) -> CreateAndSchedulePostOutput:
    """Describe a post an identical earlier request created."""
    assert post.scheduled_at_utc is not None  # checked in _reserve
    return CreateAndSchedulePostOutput(
        post_id=post.id,
        scheduled_at_utc=post.scheduled_at_utc,
        user_timezone=post.user_timezone or "UTC",
        platforms=draft.platforms,
        channels=targets,
        replayed=True,
    )


async def _create_and_schedule(
    tx: PostingTx,
    input_dto: CreateAndSchedulePostInput,
    draft: _Draft,
    targets: list[TargetChannel],
) -> CreateAndSchedulePostOutput:
    """Check media, then create, schedule and link inside ``tx``."""
    workspace_id = input_dto.workspace_id
    if draft.media_ids:
        found = await tx.workspace.get_media(workspace_id, draft.media_ids)
        check_media(workspace_id, draft.media_ids, found)

    timezone = _valid_timezone(
        input_dto.user_timezone or await tx.workspace.get_timezone(workspace_id)
    )
    target_ids = [t.id for t in targets]
    content = {
        p: {"text": draft.texts[p], "media_asset_ids": [str(m) for m in draft.media_ids]}
        for p in draft.platforms
    }

    created = await CreatePostUseCase(tx.posts).execute(
        CreatePostInput(
            workspace_id=workspace_id,
            created_by=input_dto.created_by,
            content=content,
            target_channel_ids=target_ids,
        )
    )
    scheduled = await SchedulePostUseCase(tx.posts, tx.post_channels).execute(
        SchedulePostInput(
            post_id=created.post_id,
            scheduled_at_utc=draft.scheduled_at_utc,
            user_timezone=timezone,
            target_channel_ids=target_ids,
        )
    )
    if draft.media_ids:
        await tx.post_media.link(created.post_id, draft.media_ids)

    return CreateAndSchedulePostOutput(
        post_id=created.post_id,
        scheduled_at_utc=scheduled.scheduled_at_utc,
        user_timezone=timezone,
        platforms=draft.platforms,
        channels=targets,
    )


def _valid_timezone(name: str) -> str:
    """Return ``name`` if it is a known IANA zone, else ``"UTC"`` (with a warning)."""
    zone = resolve_zone(name)
    if zone.key != name:
        logger.warning("posts.create_and_schedule.invalid_timezone", timezone=name)
    return zone.key


def _idempotency_key(
    input_dto: CreateAndSchedulePostInput, draft: _Draft, targets: list[TargetChannel]
) -> str:
    """Return a stable key for "the same post": same scope, text, accounts, media, time."""
    canonical = json.dumps(
        [
            str(input_dto.workspace_id),
            input_dto.idempotency_scope,
            draft.texts,
            sorted(str(t.id) for t in targets),
            [str(m) for m in draft.media_ids],
            draft.scheduled_at_utc.isoformat(),
        ],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
