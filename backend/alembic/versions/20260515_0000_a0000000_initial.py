"""initial schema

Revision ID: a0000000initial
Revises:
Create Date: 2026-05-15 00:00:00.000000

Tables: users, refresh_tokens, workspaces, workspace_members, channels,
oauth_states, posts, post_channels, post_media, post_versions, media_assets.

ADR-008 (UTC datetimes), ADR-009 (soft-delete columns) and platform/status
enums are all materialised here.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a0000000initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# postgresql.ENUM is used (not sa.Enum) because only postgresql.ENUM respects
# create_type=False in _on_table_create; sa.Enum silently ignores that kwarg.
workspace_role_enum = postgresql.ENUM("OWNER", "EDITOR", "VIEWER", name="workspace_role_enum", create_type=False)
platform_enum = postgresql.ENUM("instagram", "facebook", "tiktok", "twitter", name="platform_enum", create_type=False)
channel_status_enum = postgresql.ENUM("ACTIVE", "NEEDS_RECONNECT", "DISCONNECTED", name="channel_status_enum", create_type=False)
tiktok_account_type_enum = postgresql.ENUM("creator", "business", name="tiktok_account_type_enum", create_type=False)
twitter_tier_enum = postgresql.ENUM("free", "basic", "pro", name="twitter_tier_enum", create_type=False)
post_status_enum = postgresql.ENUM("DRAFT", "SCHEDULED", "PUBLISHING", "PUBLISHED", "FAILED", name="post_status_enum", create_type=False)
post_channel_status_enum = postgresql.ENUM("PENDING", "PUBLISHING", "PUBLISHED", "FAILED", name="post_channel_status_enum", create_type=False)
media_status_enum = postgresql.ENUM("PENDING", "READY", "FAILED", name="media_status_enum", create_type=False)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    ]


def _soft_delete() -> list[sa.Column]:
    return [
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("deletion_scheduled_at", sa.DateTime(timezone=True)),
    ]


def _create_enum(name: str, *values: str) -> None:
    """CREATE TYPE … AS ENUM idempotently — PostgreSQL has no CREATE TYPE IF NOT EXISTS."""
    labels = ", ".join(f"'{v}'" for v in values)
    op.execute(sa.text(
        f"DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = '{name}') "
        f"THEN CREATE TYPE {name} AS ENUM ({labels}); "
        f"END IF; END $$;"
    ))


def upgrade() -> None:
    _create_enum("workspace_role_enum", "OWNER", "EDITOR", "VIEWER")
    _create_enum("platform_enum", "instagram", "facebook", "tiktok", "twitter")
    _create_enum("channel_status_enum", "ACTIVE", "NEEDS_RECONNECT", "DISCONNECTED")
    _create_enum("tiktok_account_type_enum", "creator", "business")
    _create_enum("twitter_tier_enum", "free", "basic", "pro")
    _create_enum("post_status_enum", "DRAFT", "SCHEDULED", "PUBLISHING", "PUBLISHED", "FAILED")
    _create_enum("post_channel_status_enum", "PENDING", "PUBLISHING", "PUBLISHED", "FAILED")
    _create_enum("media_status_enum", "PENDING", "READY", "FAILED")

    # ---- users -----------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(120)),
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        *_soft_delete(),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])

    # ---- refresh_tokens --------------------------------------------------
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(255), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])

    # ---- workspaces ------------------------------------------------------
    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(60), nullable=False, unique=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("default_timezone", sa.String(64), nullable=False, server_default="UTC"),
        *_timestamps(),
        *_soft_delete(),
    )
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"])
    op.create_index("ix_workspaces_owner_id", "workspaces", ["owner_id"])
    op.create_index("ix_workspaces_deleted_at", "workspaces", ["deleted_at"])

    # ---- workspace_members ----------------------------------------------
    op.create_table(
        "workspace_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", workspace_role_enum, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_user"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])

    # ---- channels --------------------------------------------------------
    op.create_table(
        "channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("platform", platform_enum, nullable=False),
        sa.Column("external_account_id", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255)),
        sa.Column("avatar_url", sa.String(1024)),
        sa.Column("encrypted_access_token", sa.Text, nullable=False),
        sa.Column("encrypted_refresh_token", sa.Text),
        sa.Column("token_expires_at", sa.DateTime(timezone=True)),
        sa.Column("scopes", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", channel_status_enum, nullable=False, server_default="ACTIVE"),
        sa.Column("tiktok_account_type", tiktok_account_type_enum),
        sa.Column("twitter_tier", twitter_tier_enum),
        sa.Column("last_refresh_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_refresh_error", sa.Text),
        sa.Column("needs_reconnect_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        *_soft_delete(),
    )
    op.create_index("ix_channels_workspace_id", "channels", ["workspace_id"])
    op.create_index("ix_channels_deleted_at", "channels", ["deleted_at"])
    op.create_index("ix_channels_token_expiry", "channels", ["token_expires_at"])
    op.create_index(
        "ix_channels_workspace_platform_external",
        "channels",
        ["workspace_id", "platform", "external_account_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # ---- oauth_states ----------------------------------------------------
    op.create_table(
        "oauth_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "platform",
            platform_enum,
            nullable=False,
        ),
        sa.Column("state", sa.String(128), nullable=False, unique=True),
        sa.Column("code_verifier", sa.String(128)),
        sa.Column("consumed", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_oauth_states_state", "oauth_states", ["state"], unique=True)
    op.create_index("ix_oauth_states_user_id", "oauth_states", ["user_id"])

    # ---- media_assets ----------------------------------------------------
    op.create_table(
        "media_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("r2_key", sa.String(1024), nullable=False, unique=True),
        sa.Column("cdn_url", sa.String(2048), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger, nullable=False),
        sa.Column("width_px", sa.Integer),
        sa.Column("height_px", sa.Integer),
        sa.Column("duration_seconds", sa.Float),
        sa.Column("status", media_status_enum, nullable=False, server_default="PENDING"),
        *_timestamps(),
        *_soft_delete(),
    )
    op.create_index("ix_media_assets_workspace_id", "media_assets", ["workspace_id"])
    op.create_index("ix_media_assets_deleted_at", "media_assets", ["deleted_at"])

    # ---- posts -----------------------------------------------------------
    op.create_table(
        "posts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", post_status_enum, nullable=False, server_default="DRAFT"),
        sa.Column("scheduled_at_utc", sa.DateTime(timezone=True)),
        sa.Column("user_timezone", sa.String(64)),
        *_timestamps(),
        *_soft_delete(),
    )
    op.create_index("ix_posts_workspace_id", "posts", ["workspace_id"])
    op.create_index("ix_posts_status", "posts", ["status"])
    op.create_index("ix_posts_scheduled_at_utc", "posts", ["scheduled_at_utc"])
    op.create_index("ix_posts_scheduled_due", "posts", ["scheduled_at_utc", "status"])
    op.create_index("ix_posts_deleted_at", "posts", ["deleted_at"])

    # ---- post_channels ---------------------------------------------------
    op.create_table(
        "post_channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "post_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "channel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("channels.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", post_channel_status_enum, nullable=False, server_default="PENDING"),
        sa.Column("platform_post_id", sa.String(255)),
        sa.Column("platform_url", sa.String(1024)),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text),
        sa.Column("next_retry_at", sa.DateTime(timezone=True)),
        sa.Column("scheduled_at_utc", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("tiktok_disclosure_type", sa.String(40)),
        sa.Column("tiktok_allow_comment", sa.Boolean),
        sa.Column("tiktok_allow_duet", sa.Boolean),
        sa.Column("tiktok_allow_stitch", sa.Boolean),
        *_timestamps(),
    )
    op.create_index("ix_post_channels_post_id", "post_channels", ["post_id"])
    op.create_index("ix_post_channels_channel_id", "post_channels", ["channel_id"])
    op.create_index("ix_post_channels_status", "post_channels", ["status"])
    op.create_index(
        "ix_post_channels_idempotency", "post_channels", ["post_id", "scheduled_at_utc"]
    )

    # ---- post_media ------------------------------------------------------
    op.create_table(
        "post_media",
        sa.Column(
            "post_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "media_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
    )

    # ---- post_versions ---------------------------------------------------
    op.create_table(
        "post_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "post_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_snapshot", postgresql.JSONB, nullable=False),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_post_versions_post_id", "post_versions", ["post_id"])


def downgrade() -> None:
    op.drop_index("ix_post_versions_post_id", table_name="post_versions")
    op.drop_table("post_versions")

    op.drop_table("post_media")

    for ix in (
        "ix_post_channels_post_id",
        "ix_post_channels_channel_id",
        "ix_post_channels_status",
        "ix_post_channels_idempotency",
    ):
        op.drop_index(ix, table_name="post_channels")
    op.drop_table("post_channels")

    for ix in (
        "ix_posts_workspace_id",
        "ix_posts_status",
        "ix_posts_scheduled_at_utc",
        "ix_posts_scheduled_due",
        "ix_posts_deleted_at",
    ):
        op.drop_index(ix, table_name="posts")
    op.drop_table("posts")

    op.drop_index("ix_media_assets_workspace_id", table_name="media_assets")
    op.drop_index("ix_media_assets_deleted_at", table_name="media_assets")
    op.drop_table("media_assets")

    op.drop_index("ix_oauth_states_state", table_name="oauth_states")
    op.drop_index("ix_oauth_states_user_id", table_name="oauth_states")
    op.drop_table("oauth_states")

    for ix in (
        "ix_channels_workspace_platform_external",
        "ix_channels_workspace_id",
        "ix_channels_token_expiry",
        "ix_channels_deleted_at",
    ):
        op.drop_index(ix, table_name="channels")
    op.drop_table("channels")

    op.drop_index("ix_workspace_members_workspace_id", table_name="workspace_members")
    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members")
    op.drop_table("workspace_members")

    op.drop_index("ix_workspaces_slug", table_name="workspaces")
    op.drop_index("ix_workspaces_owner_id", table_name="workspaces")
    op.drop_index("ix_workspaces_deleted_at", table_name="workspaces")
    op.drop_table("workspaces")

    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_deleted_at", table_name="users")
    op.drop_table("users")

    for enum_name in (
        "media_status_enum",
        "post_channel_status_enum",
        "post_status_enum",
        "twitter_tier_enum",
        "tiktok_account_type_enum",
        "channel_status_enum",
        "platform_enum",
        "workspace_role_enum",
    ):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
