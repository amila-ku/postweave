"""ID generation helpers.

Postweave uses UUIDv7-style time-ordered IDs (via `ulid-py`) for primary keys
so DB inserts stay locality-friendly and IDs are sortable.
"""

from __future__ import annotations

from uuid import UUID

import ulid


def new_id() -> UUID:
    """Generate a fresh time-ordered UUID."""
    return ulid.new().uuid
