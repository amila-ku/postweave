"""SQLAlchemy ORM models for the posts module — Layer 4."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from core.db import Base


class PostORM(Base):
    __tablename__ = "posts"
    __table_args__ = (Index("ix_posts_scheduled_due", "scheduled_at_utc", "status"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    # Per-platform content variants: {"instagram": {...}, "twitter": {...}}
    content: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    status: Mapped[str] = mapped_column(
        Enum(
            "DRAFT",
            "SCHEDULED",
            "PUBLISHING",
            "PUBLISHED",
            "FAILED",
            name="post_status_enum",
        ),
        nullable=False,
        default="DRAFT",
        index=True,
    )

    # ADR-008: always UTC-aware
    scheduled_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # IANA tz string the user picked (e.g. "Asia/Colombo")
    user_timezone: Mapped[str | None] = mapped_column(String(64))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    deletion_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    channels: Mapped[list["PostChannelORM"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )
    media: Mapped[list["PostMediaORM"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )
    versions: Mapped[list["PostVersionORM"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )


class PostChannelORM(Base):
    __tablename__ = "post_channels"
    __table_args__ = (
        Index("ix_post_channels_idempotency", "post_id", "scheduled_at_utc", unique=False),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    post_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("posts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "channels.id",
            ondelete="NO ACTION",
            # Checked at commit, so deleting a workspace can cascade (#55).
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        Enum(
            "PENDING",
            "PUBLISHING",
            "PUBLISHED",
            "FAILED",
            name="post_channel_status_enum",
        ),
        nullable=False,
        default="PENDING",
        index=True,
    )

    # ID returned by the platform after publish (eg. "17841440000000")
    platform_post_id: Mapped[str | None] = mapped_column(String(255))
    platform_url: Mapped[str | None] = mapped_column(String(1024))
    # ADR-016: unified-provider (Post for Me) post id, persisted before polling
    # so retries and webhooks can reconcile the async publish. NULL for direct.
    provider_post_id: Mapped[str | None] = mapped_column(String(255), index=True)

    # Retry / failure tracking
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Idempotency mirror for fast lookups
    scheduled_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # TikTok-specific publishing fields (ADR-013)
    tiktok_disclosure_type: Mapped[str | None] = mapped_column(String(40))
    tiktok_allow_comment: Mapped[bool | None] = mapped_column(Boolean)
    tiktok_allow_duet: Mapped[bool | None] = mapped_column(Boolean)
    tiktok_allow_stitch: Mapped[bool | None] = mapped_column(Boolean)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    post: Mapped["PostORM"] = relationship(back_populates="channels")


class PostMediaORM(Base):
    """Join table linking a Post to its MediaAsset(s) with display order."""

    __tablename__ = "post_media"

    post_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    media_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "media_assets.id",
            ondelete="NO ACTION",
            # Checked at commit, so deleting a workspace can cascade (#55).
            deferrable=True,
            initially="DEFERRED",
        ),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    post: Mapped["PostORM"] = relationship(back_populates="media")


class PostVersionORM(Base):
    """Append-only audit trail of post content edits."""

    __tablename__ = "post_versions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    post_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("posts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    post: Mapped["PostORM"] = relationship(back_populates="versions")
