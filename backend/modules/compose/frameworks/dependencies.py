"""FastAPI dependency wiring for the compose module — Layer 4.

This is the only place where concrete adapters (Redis client, Anthropic
SDK, ToolPort implementations) are instantiated. Use cases receive only
their abstract ports.
"""

from __future__ import annotations

from functools import lru_cache

from anthropic import AsyncAnthropic
from fastapi import Depends
from redis.asyncio import Redis

from core.config import settings
from core.redis_client import get_redis

from ..interface_adapters.anthropic_llm import AnthropicLLM
from ..interface_adapters.redis_session_repository import (
    RedisComposeSessionRepository,
)
from ..interface_adapters.tools import (
    PreviewPostTool,
    RenderMediaPickerTool,
    RenderPlatformPickerTool,
    RenderPostComposerTool,
    SchedulePostTool,
    SuggestTimeSlotsTool,
)
from ..use_cases.handle_component_event import HandleComponentEventUseCase
from ..use_cases.ports import (
    ComposeSessionRepositoryPort,
    LLMPort,
    PostSchedulerPort,
    SchedulePostBridgeInput,
    SchedulePostBridgeOutput,
    ToolPort,
)
from ..use_cases.run_compose_turn import RunComposeTurnUseCase
from ..use_cases.system_prompt import COMPOSE_SYSTEM_PROMPT

# ---------------------------------------------------------------------------
# Singletons
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _anthropic_client() -> AsyncAnthropic:
    """Return a shared :class:`AsyncAnthropic` SDK client."""
    return AsyncAnthropic(api_key=settings.anthropic_api_key.get_secret_value())


# ---------------------------------------------------------------------------
# Repositories and LLM
# ---------------------------------------------------------------------------


def get_compose_session_repository(
    redis: Redis = Depends(get_redis),
) -> ComposeSessionRepositoryPort:
    """Return the Redis-backed compose session repository."""
    return RedisComposeSessionRepository(redis)


def get_llm() -> LLMPort:
    """Return the Anthropic-backed :class:`LLMPort`."""
    return AnthropicLLM(
        client=_anthropic_client(),
        model=settings.anthropic_model,
        max_tokens=settings.anthropic_max_tokens,
    )


# ---------------------------------------------------------------------------
# Post-scheduler bridge
# ---------------------------------------------------------------------------


class _NoopPostSchedulerBridge(PostSchedulerPort):
    """Phase 2 placeholder until the posts module exposes a DI entrypoint.

    Returns a synthetic ``SchedulePostBridgeOutput`` so the compose flow
    can be exercised end-to-end without the posts subsystem being live.
    The real DI wiring will replace this with
    :class:`PostsModulePostSchedulerBridge`.
    """

    async def create_and_schedule(
        self, input_dto: SchedulePostBridgeInput
    ) -> SchedulePostBridgeOutput:
        """Return a synthetic confirmation without persisting anything."""
        return SchedulePostBridgeOutput(
            post_ids=[],
            scheduled_at=input_dto.scheduled_at,
            platforms=list(input_dto.platforms),
        )


def get_post_scheduler_bridge() -> PostSchedulerPort:
    """Return a :class:`PostSchedulerPort`.

    This wiring is intentionally a no-op default in Phase 2: the bridge
    needs the posts module's create+schedule use cases plus a channel
    resolver, none of which are exposed yet. When the posts module ships
    its router + DI, this function will be updated to inject the concrete
    use cases — the rest of the compose module needs no changes.
    """
    return _NoopPostSchedulerBridge()


# ---------------------------------------------------------------------------
# Tool list
# ---------------------------------------------------------------------------


def get_tools(
    post_scheduler: PostSchedulerPort = Depends(get_post_scheduler_bridge),
) -> list[ToolPort]:
    """Return the canonical tool list exposed to the compose agent.

    Order matters: it influences the model's default preference when
    multiple tools match. We list them in the order the system prompt
    describes the flow.
    """
    return [
        RenderPlatformPickerTool(),
        RenderPostComposerTool(),
        SuggestTimeSlotsTool(),
        PreviewPostTool(),
        RenderMediaPickerTool(),
        SchedulePostTool(post_scheduler),
    ]


# ---------------------------------------------------------------------------
# Use cases
# ---------------------------------------------------------------------------


def get_run_compose_turn_use_case(
    llm: LLMPort = Depends(get_llm),
    repo: ComposeSessionRepositoryPort = Depends(get_compose_session_repository),
    tools: list[ToolPort] = Depends(get_tools),
) -> RunComposeTurnUseCase:
    """Return a configured :class:`RunComposeTurnUseCase`."""
    return RunComposeTurnUseCase(
        llm=llm,
        repo=repo,
        tools=tools,
        system_prompt=COMPOSE_SYSTEM_PROMPT,
    )


def get_handle_component_event_use_case(
    repo: ComposeSessionRepositoryPort = Depends(get_compose_session_repository),
) -> HandleComponentEventUseCase:
    """Return a configured :class:`HandleComponentEventUseCase`."""
    return HandleComponentEventUseCase(repo)
