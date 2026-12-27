# ADR-012: Worker Health Monitoring and Dead Worker Detection

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Minor — ARQ worker silent death is undetectable without explicit health checks

---

## Context

ARQ workers process scheduled post publishing jobs. If a worker process dies silently (OOM kill, segfault, deployment gone wrong), scheduled posts accumulate in the queue with no delivery and no alert. ARQ does not provide built-in worker heartbeat monitoring. Without detection, a dead worker could go unnoticed for hours — or until a user complains their posts didn't publish.

## Decision

### Heartbeat mechanism

Each ARQ worker emits a heartbeat to Redis every 60 seconds using a background coroutine started alongside the worker:

```python
# modules/scheduler/frameworks/worker.py

HEARTBEAT_KEY = "worker:heartbeat:{worker_id}"
HEARTBEAT_TTL_SECONDS = 120   # 2x the emit interval

async def heartbeat_loop(redis: Redis, worker_id: str) -> None:
    while True:
        await redis.set(
            HEARTBEAT_KEY.format(worker_id=worker_id),
            value=datetime.utcnow().isoformat(),
            ex=HEARTBEAT_TTL_SECONDS
        )
        await asyncio.sleep(60)
```

`worker_id` is `{hostname}:{pid}` — unique per process, human-readable in Redis keyspace.

### Health check endpoint

`GET /api/health/workers` (internal endpoint — not exposed publicly):

```json
{
  "workers": [
    { "id": "web-01:12345", "last_seen": "2025-01-01T10:00:00Z", "status": "alive" }
  ],
  "healthy": true,
  "min_workers_required": 1
}
```

Returns HTTP 200 if at least one worker is alive (heartbeat seen within last 120 seconds), HTTP 503 otherwise. Used by load balancer health checks and uptime monitoring.

### Scheduler lock as health signal

The scheduler lock key (`scheduler:leader_lock` from ADR-005) serves as a secondary health signal. If the key is absent for more than 90 seconds (3 missed scheduler ticks), no instance is running the scheduler. Grafana alert: `scheduler_lock_absent_seconds > 90`.

### OTel metrics

```python
# Emit from worker process
worker.heartbeat_emitted          # counter, labels: worker_id
worker.jobs_processed             # counter, labels: worker_id, job_type
worker.jobs_failed                # counter, labels: worker_id, job_type
worker.job_duration_seconds       # histogram, labels: job_type
queue.depth                       # gauge — ARQ queue length, polled every 30s
```

### Grafana alerts

| Alert | Condition | Severity |
|---|---|---|
| No worker heartbeat | No heartbeat key in Redis for 3 min | Critical |
| Scheduler lock absent | `scheduler:leader_lock` missing for 90s | Critical |
| Queue depth growing | `queue.depth` > 100 and rising for 5 min | Warning |
| Job failure rate high | `worker.jobs_failed` rate > 10% over 10 min | Warning |

### Checklist addition to §9.2 Observability

Worker health checks and heartbeat metrics are added to the per-module observability checklist for the scheduler module.

## Consequences

**Positive**
- Dead workers are detected within 3 minutes — not discovered by user complaints.
- Queue depth alert catches resource-starved worker pools before posts are significantly delayed.
- `worker_id` in heartbeat key means multi-worker deployments can identify which specific worker died.

**Negative / trade-offs**
- Heartbeat loop adds a background coroutine per worker — negligible overhead.
- `queue.depth` polling adds one Redis `ZCARD` call every 30s — negligible. *(Implemented in #71: the scheduler leader records it on each tick, since the queue is shared; ARQ's queue is a sorted set, so `ZCARD`, not `LLEN`.)*

---

## Amendment — 2025-01-15 (ADR-015: Conversational UI)

### Compose agent SSE connection monitoring

The conversational composer introduces long-lived SSE connections that require monitoring separate from ARQ worker health.

**Active sessions gauge**

Add to `core/telemetry.py`:
```python
compose_sessions_gauge = meter.create_observable_gauge(
    "compose.active_sessions",
    callbacks=[lambda: len(redis.keys("compose:active_sessions:*"))],
    description="Number of active compose SSE connections"
)
```
Emit every 30s. Grafana alert: `compose.active_sessions > 500` for 5 minutes → warning (capacity planning signal, not an error).

**SSE connection health check**

Extend `GET /api/health/workers` to include compose agent status:
```json
{
  "workers": [...],
  "compose_agent": {
    "active_sessions": 12,
    "anthropic_available": true,
    "status": "healthy"
  },
  "healthy": true
}
```

`anthropic_available` is checked by making a lightweight Anthropic API call (e.g. `models.list()`) with a 2s timeout. If this fails, the compose feature is degraded — surface this as a banner in the UI ("AI compose is temporarily unavailable") but do not return HTTP 503 for the overall health check (ARQ workers are still healthy).

**Grafana alerts — compose**

| Alert | Condition | Severity |
|---|---|---|
| Compose agent unavailable | `anthropic_available = false` for 2 min | Warning |
| SSE session spike | `compose.active_sessions` > 500 for 5 min | Warning |
| High compose error rate | `compose.run_errors / compose.run_started > 5%` over 10 min | Warning |
| Anthropic rate limit hit | `compose.rate_limited{reason=anthropic_quota}` > 10/min | Warning |

**OTel metrics added to compose module**

```python
compose.run_started          # counter: new agent turns initiated
compose.run_finished         # counter: turns completed successfully
compose.run_errors           # counter: turns that ended in RUN_ERROR
compose.turn_duration_ms     # histogram: time from RUN_STARTED to RUN_FINISHED
compose.active_sessions      # gauge: current open SSE connections
compose.rate_limited         # counter (labels: reason)
```
