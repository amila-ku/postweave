"""One authoritative list of every module's ORM models.

SQLAlchemy resolves a foreign key such as ``posts.workspace_id`` only when the
target table's model has been imported into ``Base.metadata``. The API imports
every router, and so every model; other processes don't. Without this, the
ARQ worker failed every scheduler tick with ``NoReferencedTableError``.

Call :func:`import_all_models` once at startup in any process that uses the
ORM outside the API (the ARQ worker, Alembic). Adding a module with
``frameworks/orm_models.py`` means adding it here.
"""

from __future__ import annotations

import importlib

ORM_MODULES: tuple[str, ...] = (
    "modules.auth.frameworks.orm_models",
    "modules.channels.shared.frameworks.orm_models",
    "modules.compose.frameworks.orm_models",
    "modules.media.frameworks.orm_models",
    "modules.posts.frameworks.orm_models",
    "modules.workspaces.frameworks.orm_models",
)


def import_all_models() -> None:
    """Import every module's ORM models so ``Base.metadata`` is complete."""
    for name in ORM_MODULES:
        importlib.import_module(name)
