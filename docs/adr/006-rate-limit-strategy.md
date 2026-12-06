# ADR-006: Social Platform API Rate Limit Strategy

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Major — no implementation strategy defined

---

## Context

Each social platform imposes rate limits at different granularities. With a job queue and multiple workers, rate limit state must be shared across processes — per-process in-memory counters will cause each worker to independently exhaust the quota. Hitting a rate limit and retrying immediately triggers further 429s and risks app-level API suspension.

Known limits at time of writing (verify against platform docs before implementing — these change):

| Platform | Limit type | Limit |
|---|---|---|
| Instagram Graph API | Per token | 25 calls/hour |
| Facebook Graph API | Per app per user | 200 calls/hour |
| TikTok Content API | Per app | 1000 calls/day |
| Twitter API v2 (Free tier) | Per app (write) | 17 tweets/day |
| Twitter API v2 (Basic tier) | Per app (write) | 100 tweets/day |

## Decision

Implement a **`RateLimitService`** as a Layer 2 port (abstract) with a Redis-backed Layer 3 adapter using a **sliding window counter** pattern.

### Design

```python
# shared/use_cases/ports.py  (Layer 2 — abstract)
class RateLimitPort(ABC):
    async def check_and_consume(
        self,
        platform: str,
        token_id: UUID,
        endpoint: str,
        cost: int = 1
    ) -> RateLimitResult: ...
    # Returns: { allowed: bool, remaining: int, reset_at: datetime }
```

```python
# shared/interface_adapters/rate_limit_adapter.py  (Layer 3 — Redis impl)
# Redis key: ratelimit:{platform}:{token_id}:{endpoint}:{window_bucket}
# Uses INCR + EXPIRE in a Lua script for atomicity
```

All channel gateway adapters (Instagram, Facebook, TikTok, Twitter) call `RateLimitPort.check_and_consume()` **before** making an external API call.

### On 429 response (platform returns rate limit error)

1. Parse `Retry-After` header (seconds) or `x-rate-limit-reset` (epoch).
2. Set Redis key `ratelimit:backoff:{platform}:{token_id}` with TTL = retry-after duration.
3. ARQ job raises `RateLimitedError` — ARQ re-queues with `defer_by=retry_after_seconds + jitter(0-30s)`.
4. Do **not** retry immediately — this risks API suspension.

### On approaching limit (< 20% remaining)

Emit a metric `platform.rate_limit.low_remaining` with labels `{platform, token_id}`. This surfaces in Grafana before the limit is hit, allowing observation of high-volume workspaces.

### Platform-specific notes

- **Instagram:** 25 calls/hour is per-token (per connected account), not per-app. Track per `channel.id`.
- **Twitter:** limits vary significantly by access tier. Store the user's tier in the `Channel` entity and select the correct limit. The free tier's 17 tweets/day limit makes Twitter unreliable for high-volume scheduling — surface this in the UI.
- **TikTok:** daily limits reset at midnight UTC. Use UTC day bucket in Redis key.

## Consequences

**Positive**
- Shared Redis state means all workers respect the same quota.
- Proactive limiting prevents 429s entirely under normal conditions.
- Graceful re-queue on 429 means no post is lost, just delayed.

**Negative / trade-offs**
- Every external API call now has a Redis round-trip overhead (~1ms). Acceptable.
- Rate limit counters are approximate under extreme clock skew — acceptable for this use case.
- Twitter free tier (17 tweets/day) effectively makes automated scheduling unusable for that tier — document this constraint prominently in the UI.
