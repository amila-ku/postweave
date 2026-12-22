"""SQLAlchemy ORM models for connected social channels — Layer 4.

A `Channel` is one connected external account (an Instagram page, a Twitter
user, etc). All four platforms share this table — the `platform` column
drives gateway dispatch.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from core.db import Base


class ChannelORM(Base):
    __tablename__ = "channels"
    __table_args__ = (
        Index(
            "ix_channels_workspace_platform_external",
            "workspace_id",
            "platform",
            "external_account_id",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
        Index("ix_channels_token_expiry", "token_expires_at"),
        Index("ix_channels_provider_account_id", "provider_account_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    platform: Mapped[str] = mapped_column(
        Enum("instagram", "facebook", "tiktok", "twitter", name="platform_enum"),
        nullable=False,
    )
    external_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(String(1024))

    # Encrypted via Fernet (core.security.TokenEncryption) — never store raw.
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_refresh_token: Mapped[str | None] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    status: Mapped[str] = mapped_column(
        Enum(
            "ACTIVE",
            "NEEDS_RECONNECT",
            "DISCONNECTED",
            name="channel_status_enum",
        ),
        nullable=False,
        default="ACTIVE",
    )

    # Platform-specific extras
    # ADR-016: "direct" = we hold encrypted tokens from our own platform app;
    # "postforme" = Post for Me holds the tokens, only its account id is here.
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="direct")
    provider_account_id: Mapped[str | None] = mapped_column(String(255))
    tiktok_account_type: Mapped[str | None] = mapped_column(
        Enum("creator", "business", name="tiktok_account_type_enum")
    )
    twitter_tier: Mapped[str | None] = mapped_column(
        Enum("free", "basic", "pro", name="twitter_tier_enum")
    )

    last_refresh_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_refresh_error: Mapped[str | None] = mapped_column(Text)
    needs_reconnect_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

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


class OAuthStateORM(Base):
    """CSRF state token issued during OAuth init, validated on callback (§8.5)."""

    __tablename__ = "oauth_states"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(
        Enum("instagram", "facebook", "tiktok", "twitter", name="platform_enum", create_type=False),
        nullable=False,
    )
    state: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    code_verifier: Mapped[str | None] = mapped_column(String(128))  # PKCE
    consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
