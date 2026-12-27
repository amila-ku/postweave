# ADR-005: Scheduler Concurrency and Distributed Locking

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Critical — multi-instance scheduler causes duplicate posts

---

## Context

The original plan stated "APScheduler polls the DB every 30s and enqueues ARQ jobs." In any production deployment with more than one backend instance (horizontal scaling, rolling deploys, even just a redeploy with overlap), every instance runs its own APScheduler. All instances simultaneously query for due posts and enqueue the same jobs, causing duplicate publishes to social platforms before any idempotency check fires. This is a production correctness bug, not just a performance concern — duplicate posts visible to end users is a critical user-facing failure.

Three approaches were evaluated:

**Option A — Dedicated scheduler process (single replica)**  
Run APScheduler in a separate process with `replicas: 1`. Worker pool scales independently.  
Pros: simple, no locking code. Cons: single point of failure; rolling deploys cause scheduling gaps.

**Option B — Redis distributed lock (SETNX with TTL)**  
Each instance attempts to acquire a Redis lock before running the scheduler tick. Only the lock holder enqueues jobs.  
Pros: works with any number of instances; automatic failover when lock holder dies (TTL expires).  
Cons: adds Redis as a correctness dependency (already a dependency for ARQ).

**Option C — PostgreSQL advisory locks**  
Use `pg_try_advisory_lock()` around the scheduling query. Only the session holding the lock runs the query.  
Pros: no additional infrastructure. Cons: ties scheduler to DB connection lifecycle; lock held for query duration only (not between polls).

## Decision

**Option B — Redis distributed lock** using the Redlock algorithm (single-instance simplified version is sufficient for our deployment topology).

Implementation:

```python
# modules/scheduler/frameworks/scheduler_worker.py

SCHEDULER_LOCK_KEY = "scheduler:leader_lock"
SCHEDULER_LOCK_TTL_SECONDS = 45   # > poll interval (30s), < 2x poll interval

async def scheduler_tick(redis: Redis) -> None:
    """Runs every 30s. Only the lock holder enqueues jobs."""
    acquired = await redis.set(
        SCHEDULER_LOCK_KEY,
        value=socket.gethostname(),   # store holder identity for debugging
        nx=True,                       # SET if Not eXists
        ex=SCHEDULER_LOCK_TTL_SECONDS
    )
    if not acquired:
        return   # another instance is the current leader — skip this tick

    try:
        await _enqueue_due_posts()
        await _enqueue_token_refreshes()
    finally:
        # Only release if we still hold the lock (check value before delete)
        await _safe_release_lock(redis, SCHEDULER_LOCK_KEY)
```

Lock TTL is set to 45 seconds — longer than the 30-second poll interval so the lock outlives one tick, but short enough that a dead leader is replaced within 45 seconds (at most one missed scheduling cycle).

### ARQ job idempotency (still required)

The distributed lock prevents duplicate enqueue under normal conditions. Idempotency at the job level is still required as a defence-in-depth measure for edge cases (Redis failover, network partition during lock release). Jobs use the post's `id` + `scheduled_at` as an idempotency key stored in Redis with TTL equal to the scheduling window.

### Scheduler health check

The lock key in Redis doubles as a health signal: if `scheduler:leader_lock` has not been refreshed in 90 seconds (3 missed ticks), a Grafana alert fires. See ADR-009 (worker health checks).

### Implementation notes (added for #54)

The example above releases the lock after every tick, which leaves `scheduler:leader_lock` absent between ticks and would make the health check fire constantly. The implementation uses **sticky leadership** instead:

- **Where it runs.** The ARQ worker starts the scheduler in `on_startup` and stops it in `on_shutdown` (`core/worker.py` → `modules/scheduler/frameworks/scheduler.py`). Every worker process runs one, and the lock makes only one act.
- **Sticky lock.** Each process keeps one `SchedulerLeaderLock` and calls `acquire_or_extend()` on every run. The leader extends its own key, and the others keep failing to set it. The key therefore exists whenever a live leader exists, which is what the health check needs. A dead leader's key expires after 45 s, and another worker takes over on its next tick. The value is `hostname:pid:random`.
- **Jobs.** The leader runs three jobs:
  - every 30 s, poll due posts and enqueue `publish_post_job` (the first tick runs at startup);
  - every 4 hours (00:00, 04:00, … UTC), enqueue token refreshes (ADR-007);
  - daily at 03:00 UTC, enqueue `gdpr_purge_job`, with a per-day job id (ADR-009).
- **Shutdown.** APScheduler cancels running jobs on shutdown. A tick cancelled between committing PUBLISHING and enqueueing would strand posts, so job work runs as a shielded task. `stop_scheduler` waits up to 30 s for it, then releases the lock so another worker can lead at once.
- **Queue.** Jobs are enqueued through the worker's own ARQ client (`ctx["redis"]`), whose default queue is the worker's `postweave:jobs`.

## Consequences

**Positive**
- Correct under horizontal scaling and rolling deploys.
- Automatic leader election — no manual intervention when the current leader instance restarts.
- Lock holder identity stored in Redis value aids debugging.

**Negative / trade-offs**
- Redis becomes a correctness dependency (not just a performance dependency). Redis unavailability means no scheduling. Mitigated by Redis persistence config (see ADR-011).
- Lock TTL requires tuning if poll interval changes — document the relationship: `TTL = poll_interval * 1.5`.
