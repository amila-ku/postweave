"""provider columns for unified-provider channels (ADR-016)

Revision ID: b1postforme01
Revises: a0000000initial
Create Date: 2026-06-01 00:00:00.000000

Adds ``channels.provider`` (``direct`` | ``postforme``; free ``String(20)`` so
adding another provider later needs no migration) and
``channels.provider_account_id`` (the provider's social-account id, NULL for
direct channels), plus ``post_channels.provider_post_id`` used to reconcile
the provider's async publishing via polling and webhooks.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1postforme01"
down_revision: str | None = "a0000000initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add provider columns + indexes."""
    op.add_column(
        "channels",
        sa.Column("provider", sa.String(length=20), nullable=False, server_default="direct"),
    )
    op.add_column(
        "channels",
        sa.Column("provider_account_id", sa.String(length=255), nullable=True),
    )
    op.create_index("ix_channels_provider_account_id", "channels", ["provider_account_id"])
    op.add_column(
        "post_channels",
        sa.Column("provider_post_id", sa.String(length=255), nullable=True),
    )
    op.create_index("ix_post_channels_provider_post_id", "post_channels", ["provider_post_id"])


def downgrade() -> None:
    """Drop provider columns + indexes."""
    op.drop_index("ix_post_channels_provider_post_id", table_name="post_channels")
    op.drop_column("post_channels", "provider_post_id")
    op.drop_index("ix_channels_provider_account_id", table_name="channels")
    op.drop_column("channels", "provider_account_id")
    op.drop_column("channels", "provider")
