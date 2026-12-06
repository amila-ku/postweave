# ADR-011: Redis Persistence and Eviction Policy

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Minor — undocumented, but Redis is now a correctness dependency (ADR-005)

---

## Context

Redis is used for: ARQ job queue, scheduler distributed lock (ADR-005), rate limit counters (ADR-006), JWT refresh tokens and deny-list (ADR-003), and session/lock heartbeats (ADR-005). With ADR-005, Redis has been elevated from a performance dependency to a **correctness dependency** — Redis unavailability stops scheduling entirely. This changes the persistence and eviction requirements.

Default Redis configuration has no persistence (data lost on restart) and uses `noeviction` policy (rejects writes when memory is full). Neither default is appropriate for production.

## Decision

### Persistence: RDB + AOF

Enable both persistence modes:

**RDB (snapshot):** `save 900 1` (snapshot if ≥1 key changed in 900s), `save 300 10`, `save 60 10000`.  
Purpose: fast recovery point on restart.

**AOF (append-only file):** `appendonly yes`, `appendfsync everysec`.  
Purpose: at-most-1-second data loss on crash. `everysec` balances durability vs performance (full sync on every write would be too slow for rate limit counters).

### Eviction policy: `volatile-lru`

`maxmemory-policy volatile-lru` — evict least recently used keys **that have a TTL set** when memory is full. Keys without TTL (ARQ job queue entries, scheduler lock) are never evicted.

This is safe because:
- All rate limit counters have TTLs (hourly/daily windows).
- JWT deny-list entries have TTLs (token expiry).
- ARQ job queue entries have no TTL — they will never be evicted.
- Scheduler lock has a TTL — but it is re-acquired every 30s, so eviction is recoverable within one poll cycle.

### Memory allocation

Set `maxmemory` explicitly. Recommended starting point: 256MB for early-stage deployment. Monitor `redis_memory_used_bytes` in Grafana and increase before hitting the limit.

### Redis Sentinel / Cluster (Phase 2)

For initial deployment, a single Redis instance with persistence is acceptable. When deploying to production at scale (Phase 2), use **Redis Sentinel** (3-node: 1 primary + 2 replicas + 3 sentinels) for automatic failover. Redis Cluster is overkill until data exceeds single-node memory limits.

### Docker Compose configuration

```yaml
# docker-compose.yml
redis:
  image: redis:7-alpine
  command: >
    redis-server
    --appendonly yes
    --appendfsync everysec
    --maxmemory 256mb
    --maxmemory-policy volatile-lru
    --save 900 1 --save 300 10 --save 60 10000
  volumes:
    - redis_data:/data
```

## Consequences

**Positive**
- ARQ jobs survive Redis restart — no lost scheduled posts on deploy.
- Rate limit state survives restart — prevents post-restart rate limit quota reset.
- `volatile-lru` eviction protects queue integrity while allowing cache-like keys to be evicted under memory pressure.

**Negative / trade-offs**
- AOF + RDB persistence increases Redis disk I/O. On SSD-backed hosts this is negligible.
- `appendfsync everysec` means up to 1 second of data loss on hard crash. Acceptable — ARQ jobs are idempotent (ADR-005) and the scheduler will re-enqueue missed posts on next tick.

---

## Amendment — 2025-01-15 (ADR-015: Conversational UI)

### New Redis key spaces from conversational UI

The following key patterns are added to the Redis keyspace by the compose feature:

| Key pattern | Type | TTL | Purpose |
|---|---|---|---|
| `compose:session:{user_id}:{session_id}` | Hash | 24h | Message history per session |
| `compose:active_sessions:{user_id}` | Set | 5 min (refreshed on activity) | Active SSE connection tracking |
| `compose:anthropic:{workspace_id}:{minute_bucket}` | String (counter) | 120s | Anthropic RPM rate limit (ADR-006) |

### Memory impact estimate

Each compose session message history:
- Average message: ~500 bytes (text + component payload JSON)
- Average session: ~20 turns = ~10KB per session
- 1,000 concurrent active sessions = ~10MB

Well within the 256MB Redis `maxmemory` allocation from the original ADR-011.

### Eviction policy — compose keys

All compose session keys have TTLs set, so they are eligible for `volatile-lru` eviction if memory pressure occurs. This is safe: an evicted session simply loses its history — the user sees a fresh conversation on the next message. The `active_sessions` set being evicted is also recoverable — the SSE connection will simply re-register on the next heartbeat.

**Important:** `compose:active_sessions:{user_id}` must NOT be allowed to grow unbounded. The 5-minute TTL (refreshed on activity) ensures stale connections are cleaned up. The per-user session limit of 2 concurrent sessions (ADR-006 amendment) also caps growth.

### Keyspace notifications (optional — Phase 3)

If session expiry notifications are needed (e.g. to clean up server-side SSE connections), enable Redis keyspace notifications:
```
notify-keyspace-events "Ex"   # Expired events only
```
Subscribe to `__keyevent@0__:expired` on the backend to detect session expiry. Only enable if needed — keyspace notifications add Redis CPU overhead.
