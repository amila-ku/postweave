"""check post fan-out FKs at commit so the workspace purge can cascade (#55)

Revision ID: c1fknoaction
Revises: b1postforme01
Create Date: 2026-12-28 00:00:00.000000

``post_channels.channel_id`` and ``post_media.media_id`` were
``ON DELETE RESTRICT``. Deleting a workspace cascades to ``channels``,
``media_assets`` and ``posts``. Postgres runs each cascade branch as its own
internal statement, so when the ``channels`` branch ran, the fan-out rows that
the ``posts`` branch would remove were still there, and the GDPR purge
(ADR-009) failed for any workspace with posts. ``NO ACTION`` alone has the same
problem: it is checked at the end of each cascade statement, not of the whole
delete.

Both keys become ``NO ACTION DEFERRABLE INITIALLY DEFERRED``: checked at
commit, after every cascade branch has run. Deleting a channel or media asset
that a post still uses, on its own, is still refused (at commit).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c1fknoaction"
down_revision: str | None = "b1postforme01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FKS = (
    # (constraint, table, column, referred table)
    ("post_channels_channel_id_fkey", "post_channels", "channel_id", "channels"),
    ("post_media_media_id_fkey", "post_media", "media_id", "media_assets"),
)


def _recreate(ondelete: str, *, deferred: bool) -> None:
    """Drop and re-add both foreign keys with the given ON DELETE action."""
    for name, table, column, referred in _FKS:
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(
            name,
            table,
            referred,
            [column],
            ["id"],
            ondelete=ondelete,
            deferrable=deferred or None,
            initially="DEFERRED" if deferred else None,
        )


def upgrade() -> None:
    """RESTRICT → NO ACTION, checked at commit, on the two fan-out foreign keys."""
    _recreate("NO ACTION", deferred=True)


def downgrade() -> None:
    """Back to immediate RESTRICT (the purge fails again for workspaces with posts)."""
    _recreate("RESTRICT", deferred=False)
