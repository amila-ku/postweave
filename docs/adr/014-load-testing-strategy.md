# ADR-014: Load Testing Strategy

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Minor — entirely absent from original plan

---

## Context

A scheduling platform has predictable traffic spike patterns — users tend to schedule posts for Monday mornings and social-media-optimal time slots (e.g. 9 AM, 12 PM, 6 PM in various timezones). This creates burst load on the scheduler and publisher at predictable times. Without load testing, the first production spike will be the first time the system is tested under realistic concurrency.

## Decision

Use **k6** for load testing (lightweight, JS-based, CI-friendly, outputs OTel-compatible metrics).

### Test scenarios (run before Phase 2 ships)

**Scenario 1 — Scheduling burst**  
Simulate 200 concurrent users each scheduling 5 posts simultaneously.  
Target: p95 latency < 500ms for `POST /api/v1/posts/{id}/schedule`.

**Scenario 2 — Publish spike**  
Enqueue 1000 posts all scheduled for the same minute. Measure time for all jobs to be processed by ARQ workers.  
Target: all 1000 posts processed within 10 minutes (100 posts/minute throughput per worker).

**Scenario 3 — Concurrent OAuth flows**  
50 simultaneous OAuth callback completions (token exchange + storage).  
Target: p95 latency < 1s; no token storage race conditions.

**Scenario 4 — Media upload throughput**  
20 concurrent presigned URL requests + uploads of 50MB video files.  
Target: presigned URL generation p95 < 200ms; uploads handled by R2 directly (not API server).

**Scenario 5 — API read under load**  
500 concurrent users fetching their post calendar (30-day view).  
Target: p95 latency < 300ms with DB query optimised (index on `workspace_id, scheduled_at`).

### Performance targets (SLOs)

| Endpoint category | p50 | p95 | p99 |
|---|---|---|---|
| Read (GET) | < 100ms | < 300ms | < 500ms |
| Write (POST/PATCH) | < 200ms | < 500ms | < 1s |
| OAuth callback | < 500ms | < 1s | < 2s |
| Media presigned URL | < 100ms | < 200ms | < 400ms |

### CI integration

Load tests run in a **weekly scheduled pipeline** against the staging environment, not on every PR (too slow and disruptive). The weekly run produces a benchmark report stored as a CI artifact. A PR-level smoke test (10 VUs, 30 seconds) validates no catastrophic regression.

### Reporting

k6 outputs metrics to the OTel collector running in staging. Results are visible in the existing Grafana dashboards — no separate tooling needed.

## Consequences

**Positive**
- Publish spike scenario tests the most likely production failure mode before it happens.
- SLOs defined upfront create a contract for performance regressions.
- Weekly CI run catches gradual performance degradation across the release cycle.

**Negative / trade-offs**
- Load tests require a staging environment that mirrors production — this is already required by ADR-002.
- 1000-post publish spike test requires seeding test data — add a `load_test_seed` fixture to the test tooling.
- Weekly pipeline adds ~15 minutes to the CI schedule — acceptable.

---

## Amendment — 2025-01-15 (ADR-015: Conversational UI)

### New load test scenario — Compose SSE concurrency

**Scenario 6 — Concurrent compose sessions (SSE)**  
Simulate 100 concurrent users each completing a full compose flow (3 turns: intent → platform selection → schedule confirmation).  
Target: p95 time-to-first-token < 1s; p95 full compose flow < 10s; no SSE connection drops.

```javascript
// infra/load-tests/compose-concurrent.js (k6)
import { check } from 'k6';
import { SSEClient } from 'k6/experimental/streams';

export const options = {
  vus: 100,
  duration: '3m',
};

export default function () {
  const client = new SSEClient(`${BASE_URL}/api/v1/compose/stream`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
    body: JSON.stringify({ message: 'Post a product update on Instagram' }),
  });
  
  let firstTokenTime = null;
  client.on('message', (event) => {
    if (!firstTokenTime && event.type === 'TEXT_MESSAGE_CONTENT') {
      firstTokenTime = Date.now() - start;
    }
  });

  check(client, {
    'first token < 1s': () => firstTokenTime < 1000,
    'no errors': () => !client.error,
  });
}
```

**Scenario 7 — A2UI component rendering under message burst**  
Simulate 50 users each receiving 5 rapid STATE_DELTA events per second (simulates streaming component updates).  
Target: no dropped events; UI remains responsive (measure with Playwright `--reporter=performance`).  
This is a frontend-focused test run with Playwright's performance APIs, not k6.

### Updated SLO table

| Endpoint category | p50 | p95 | p99 |
|---|---|---|---|
| Read (GET) | < 100ms | < 300ms | < 500ms |
| Write (POST/PATCH) | < 200ms | < 500ms | < 1s |
| OAuth callback | < 500ms | < 1s | < 2s |
| Media presigned URL | < 100ms | < 200ms | < 400ms |
| **Compose SSE first token** | **< 400ms** | **< 1s** | **< 2s** |
| **Compose SSE full turn** | **< 3s** | **< 10s** | **< 20s** |

### Compose load test in CI

Scenario 6 is added to the weekly scheduled pipeline (same cadence as scenarios 1–5 per the original ADR-014). It requires `ANTHROPIC_API_KEY` in the CI environment and will consume Anthropic API quota — use a dedicated low-cost CI key with its own rate limit budget.

### Cost monitoring

Compose load tests generate real Anthropic API costs. Track `compose.anthropic_tokens_used` metric (add to OTel) and set a monthly CI spend budget alert. If CI token usage exceeds `ANTHROPIC_CI_TOKEN_BUDGET` per run, fail the load test with an informational message rather than running it.
