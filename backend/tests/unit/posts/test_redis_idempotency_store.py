"""Unit tests for :class:`RedisIdempotencyStore` (Redis mocked).

The Lua compare-and-set scripts run on the server, so they are exercised
against a real Redis in the manual smoke test, not here.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock
from uuid import uuid4

from modules.posts.interface_adapters.redis_idempotency_store import (
    DONE_TTL_SECONDS,
    PENDING_TTL_SECONDS,
    RedisIdempotencyStore,
)
from modules.posts.use_cases.ports import StoredScheduleResult


def _redis(set_results: list[object], get_result: object = None) -> AsyncMock:
    redis = AsyncMock()
    redis.set = AsyncMock(side_effect=set_results)
    redis.get = AsyncMock(return_value=get_result)
    return redis


async def test_reserve_claims_with_nx_and_short_ttl() -> None:
    redis = _redis([True])
    res = await RedisIdempotencyStore(redis).reserve("k")
    assert res.token is not None and res.existing is None and not res.in_progress
    args, kwargs = redis.set.call_args
    assert args[0] == "posts:idem:k"
    assert json.loads(args[1]) == {"state": "pending", "token": res.token}
    assert kwargs == {"nx": True, "ex": PENDING_TTL_SECONDS}


async def test_reserve_returns_existing_done_result() -> None:
    post_id = uuid4()
    redis = _redis([None], json.dumps({"state": "done", "post_id": str(post_id)}))
    res = await RedisIdempotencyStore(redis).reserve("k")
    assert res.existing == StoredScheduleResult(post_id=post_id) and res.token is None


async def test_reserve_reports_pending_claim_as_in_progress() -> None:
    redis = _redis([None], json.dumps({"state": "pending", "token": "other"}))
    assert (await RedisIdempotencyStore(redis).reserve("k")).in_progress


async def test_reserve_treats_corrupt_value_as_in_progress() -> None:
    redis = _redis([None], "not json")
    assert (await RedisIdempotencyStore(redis).reserve("k")).in_progress


async def test_reserve_retries_once_if_key_expired_between_calls() -> None:
    redis = _redis([None, True], None)
    res = await RedisIdempotencyStore(redis).reserve("k")
    assert res.token is not None and redis.set.await_count == 2


async def test_complete_and_release_use_token_checked_scripts() -> None:
    redis = AsyncMock()
    redis.eval = AsyncMock(return_value=1)
    store = RedisIdempotencyStore(redis)
    post_id = uuid4()

    await store.complete("k", "tok", StoredScheduleResult(post_id=post_id))
    _, numkeys, key, token, value, ttl = redis.eval.call_args.args
    assert (numkeys, key, token, ttl) == (1, "posts:idem:k", "tok", str(DONE_TTL_SECONDS))
    assert json.loads(value) == {"state": "done", "post_id": str(post_id)}

    await store.release("k", "tok")
    assert redis.eval.call_args.args[1:] == (1, "posts:idem:k", "tok")


async def test_forget_only_deletes_the_observed_result() -> None:
    redis = AsyncMock()
    post_id = uuid4()
    await RedisIdempotencyStore(redis).forget("k", post_id)
    redis.delete.assert_not_awaited()
    script, numkeys, key, arg = redis.eval.await_args.args
    assert "'done'" in script and numkeys == 1
    assert (key, arg) == ("posts:idem:k", str(post_id))
