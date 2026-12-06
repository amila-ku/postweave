"""Tool-implementation helpers shared across the compose tools.

Kept private (``_common``) so it cannot be imported from outside the
package. Tools call :func:`stable_component_id` to produce IDs that are
deterministic within a turn but unique across turns.
"""

from __future__ import annotations

import json
import uuid


def stable_component_id(prefix: str) -> str:
    """Return a fresh component id of the form ``{prefix}-{short-uuid}``.

    Frontend uses these ids for STATE_DELTA targeting and `$ref:` bindings.
    """
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def summarise_for_llm(component_type: str, props: dict[str, object]) -> str:
    """Return a compact JSON summary suitable for the tool_result content.

    The LLM does not see the rendered UI — it only sees this string. We
    keep it small but informative so the model can reason about the next
    step without flooding context.
    """
    return json.dumps({"component": component_type, "props": props}, separators=(",", ":"))
