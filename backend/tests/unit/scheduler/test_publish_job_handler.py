"""Unit tests for the ARQ publish job handler's retry wiring (CLAUDE.md §8.6)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from arq import Retry

from modules.posts.entities.post_channel import PostChannelStatus
from modules.scheduler.frameworks import worker as job
from modules.scheduler.use_cases.publish_post_channel import PublishPostChannelOutput


def _patch(monkeypatch: pytest.MonkeyPatch, output: PublishPostChannelOutput) -> list[Any]:
    """Replace the session and use case; return the inputs the use case received."""
    seen: list[Any] = []

    @asynccontextmanager
    async def fake_session() -> Any:
        yield object()

    class FakeUseCase:
        def __init__(self, *_args: Any) -> None:
            pass

        async def execute(self, input_dto: Any) -> PublishPostChannelOutput:
            seen.append(input_dto)
            return output

    monkeypatch.setattr(job, "session_scope", fake_session)
    monkeypatch.setattr(job, "PublishPostChannelUseCase", FakeUseCase)
    monkeypatch.setattr(job, "ChannelPublisherFactory", lambda **_kw: AsyncMock())
    return seen


def _output(*, will_retry: bool, retry_after: int | None) -> PublishPostChannelOutput:
    return PublishPostChannelOutput(
        post_channel_id=uuid4(),
        status=PostChannelStatus.PENDING if will_retry else PostChannelStatus.FAILED,
        success=False,
        retry_after=retry_after,
        error="429",
        will_retry=will_retry,
    )


@pytest.mark.asyncio
async def test_a_retry_raises_arq_retry_after_the_hint_plus_jitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _patch(monkeypatch, _output(will_retry=True, retry_after=30))

    with pytest.raises(Retry) as raised:
        await job.handle_publish_post_channel({"job_try": 2}, str(uuid4()))

    assert seen[0].attempt == 2
    defer_ms = raised.value.defer_score
    assert defer_ms is not None
    assert 30_000 <= defer_ms <= (30 + job.RETRY_JITTER_MAX_SECONDS) * 1000


@pytest.mark.asyncio
async def test_a_terminal_failure_returns_a_result(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, _output(will_retry=False, retry_after=None))

    result = await job.handle_publish_post_channel({"job_try": 3}, str(uuid4()))

    assert result["status"] == "FAILED"
