"""The shared ORM model registry is complete (#54).

The ARQ worker failed every scheduler tick with ``NoReferencedTableError``
because it never imported the workspaces models. In-process tests can't see
this, as other tests import every model, so these checks read the source tree
and run a fresh interpreter.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core.orm_registry import ORM_MODULES

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]


def test_every_orm_models_file_is_registered() -> None:
    found = {
        ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for path in (BACKEND / "modules").rglob("frameworks/orm_models.py")
    }
    assert found == set(ORM_MODULES)


def test_a_fresh_process_resolves_every_foreign_key_after_import_all_models() -> None:
    script = (
        "import core.worker\n"
        "from core.orm_registry import import_all_models\n"
        "import_all_models()\n"
        "from core.db import Base\n"
        "for table in Base.metadata.tables.values():\n"
        "    for fk in table.foreign_keys:\n"
        "        fk.column  # raises NoReferencedTableError if the target is missing\n"
    )
    # A fixed script run with the test's own interpreter: no untrusted input.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], cwd=BACKEND, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
