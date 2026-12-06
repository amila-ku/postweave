"""Shared Pydantic response schemas.

RFC 9457 ProblemDetail + the {data, meta} response envelope used by all
public endpoints per §7.9.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ProblemDetail(BaseModel):
    """RFC 9457 ProblemDetail body."""

    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None

    model_config = ConfigDict(extra="allow")


class Meta(BaseModel):
    """Response envelope metadata."""

    request_id: str | None = None
    next_cursor: str | None = None
    page: int | None = None
    page_size: int | None = None
    total: int | None = None


class Envelope(BaseModel, Generic[T]):
    """Standard `{data, meta}` API response envelope."""

    data: T
    meta: Meta = Field(default_factory=Meta)


def envelope(data: T, *, meta: Meta | None = None) -> dict[str, Any]:
    """Convenience constructor producing a serialisable envelope dict."""
    return {"data": data, "meta": (meta or Meta()).model_dump(exclude_none=True)}
