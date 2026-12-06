# ADR-010: Database Connection Pool Configuration

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Major — asyncpg defaults will cause production connection exhaustion

---

## Context

SQLAlchemy's default async connection pool size is 5 connections with 10 overflow. With multiple Uvicorn workers and ARQ workers all connecting to the same PostgreSQL instance, the default configuration will exhaust PostgreSQL's `max_connections` (default: 100) under moderate load. Connection exhaustion causes `TimeoutError` under load and is a common production outage pattern that is invisible in development (single process, low concurrency).

## Decision

### Connection pool sizing formula

```
pool_size = floor(postgres_max_connections / (uvicorn_workers + arq_workers + 2))
```

The `+2` reserves connections for admin tooling and migrations.

For initial deployment (1 Uvicorn process with 4 workers + 2 ARQ workers):
```
pool_size = floor(100 / (4 + 2 + 2)) = 12
max_overflow = pool_size * 1.5 = 18
```

These are configured via env vars so they can be tuned per-environment without code changes.

### SQLAlchemy configuration

```python
# core/database.py
engine = create_async_engine(
    settings.DATABASE_URL,
    pool_size=settings.DB_POOL_SIZE,           # default: 12
    max_overflow=settings.DB_MAX_OVERFLOW,     # default: 18
    pool_timeout=30,                           # seconds to wait for a connection
    pool_recycle=1800,                         # recycle connections after 30 min
    pool_pre_ping=True,                        # verify connection alive before use
)
```

`pool_pre_ping=True` is mandatory — it detects and replaces stale connections that were dropped by PostgreSQL or a load balancer, preventing `SSL connection has been closed unexpectedly` errors in production.

### PgBouncer (Phase 2 / when scaling past 3 app instances)

For deployments with more than 3 app instances, add **PgBouncer in transaction mode** as a sidecar container. PgBouncer multiplexes many application connections into fewer PostgreSQL connections:

```
App instances (N × pool_size connections) → PgBouncer → PostgreSQL (fixed pool)
```

Transaction mode is appropriate because SQLAlchemy's asyncpg driver returns connections to the pool between transactions (not between statements), which is compatible with PgBouncer transaction mode.

### Observability

Add pool metrics to the OTel setup in `core/telemetry.py`:

```python
# Emit these metrics every 30s via a background task
db.pool.size           # configured pool size
db.pool.checked_out    # connections currently in use
db.pool.overflow       # overflow connections in use
db.pool.queue_size     # requests waiting for a connection
```

Create a Grafana alert: if `db.pool.checked_out / (db.pool.size + db.pool.overflow) > 0.8` for more than 60 seconds, trigger a warning alert.

## Environment variables added

```
DB_POOL_SIZE=12
DB_MAX_OVERFLOW=18
DB_POOL_TIMEOUT=30
```

## Consequences

**Positive**
- Connection exhaustion is prevented under expected load.
- `pool_pre_ping` eliminates stale connection errors after network hiccups.
- Pool metrics in Grafana give visibility before problems occur.

**Negative / trade-offs**
- Pool sizing requires knowing the number of workers at deploy time — document the formula so it is recalculated when scaling.
- `pool_pre_ping` adds one lightweight query per connection checkout — negligible overhead.
