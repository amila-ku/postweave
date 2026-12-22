# Architecture Decision Records

This directory contains all Architecture Decision Records (ADRs) for the Postweave platform.

Each ADR records a significant architectural decision: the context that led to it, the decision made, and the consequences. ADRs are append-only — once accepted, the original text is never edited. Amendments are appended as dated sections at the bottom.

---

## Index

| # | Title | Status | Affects |
|---|---|---|---|
| [001](001-clean-architecture.md) | Adopt Clean Architecture for Backend | ✅ Accepted | All backend modules |
| [002](002-cicd-pipeline.md) | CI/CD Pipeline Design | ✅ Accepted | All modules · **Amended ADR-015** |
| [003](003-authentication-strategy.md) | API Authentication Strategy (JWT RS256) | ✅ Accepted | Auth module, all endpoints |
| [004](004-media-storage.md) | Media Storage Backend (Cloudflare R2) | ✅ Accepted | Media module · **Amended ADR-015** |
| [005](005-scheduler-distributed-locking.md) | Scheduler Concurrency and Distributed Locking | ✅ Accepted | Scheduler module |
| [006](006-rate-limit-strategy.md) | Social Platform API Rate Limit Strategy | ✅ Accepted | All channel gateways · **Amended ADR-015** |
| [007](007-token-refresh-scheduling.md) | OAuth Token Proactive Refresh Scheduling | ✅ Accepted | Scheduler module, all channels |
| [008](008-timezone-handling.md) | Multi-Timezone Scheduling Strategy | ✅ Accepted | Posts module, frontend · **Amended ADR-015** |
| [009](009-gdpr-data-deletion.md) | GDPR Compliance and Data Deletion Flows | ✅ Accepted | All user-content modules · **Amended ADR-015** |
| [010](010-database-connection-pooling.md) | Database Connection Pool Configuration | ✅ Accepted | `core/db.py` |
| [011](011-redis-persistence.md) | Redis Persistence and Eviction Policy | ✅ Accepted | Infrastructure · **Amended ADR-015** |
| [012](012-worker-health-monitoring.md) | Worker Health Monitoring and Dead Worker Detection | ✅ Accepted | Scheduler module · **Amended ADR-015** |
| [013](013-tiktok-integration-scope.md) | TikTok Integration Scope and App Review | ✅ Accepted | TikTok channel module · **Deferred by ADR-016** |
| [014](014-load-testing-strategy.md) | Load Testing Strategy | ✅ Accepted | All modules · **Amended ADR-015** |
| [015](015-conversational-ui-agui.md) | Conversational UI Architecture and AG-UI / A2UI Protocol | ✅ Accepted | Frontend, Compose module |
| [016](016-postforme-provider.md) | Post for Me as the Social Provider, with Per-Channel Provider Routing | ✅ Accepted | Channels, Scheduler · **Defers ADR-013** |
| [017](017-refresh-token-httponly-cookie.md) | Refresh Token in an HttpOnly Cookie, Access Token in Memory | ✅ Accepted | Auth module, frontend API client · **Refines ADR-003** |

---

## How to Add a New ADR

1. Pick the next sequential number.
2. Use the template at the end of this file.
3. If the decision amends an existing ADR, append an amendment section to that ADR.
4. Update this index.
5. Update `CLAUDE.md §1` ADR index and any affected sections.
6. Commit as: `docs(adr): add ADR-NNN short-title`

## Status Definitions

| Status | Meaning |
|---|---|
| **Proposed** | Under discussion — not yet binding |
| **Accepted** | Binding — all new code must follow this decision |
| **Deprecated** | Was accepted, now discouraged — existing code may still use it |
| **Superseded** | Replaced by a newer ADR — see linked successor |

## Template

```markdown
# ADR-NNN: Title

**Status:** Proposed | Accepted | Deprecated | Superseded by ADR-XXX
**Date:** YYYY-MM-DD
**Deciders:** [names or roles]
**Supersedes:** ADR-XXX (if applicable)
**Affected by:** ADR-XXX (if applicable)

## Context
[What is the problem or situation that requires a decision?]

## Decision
[What was decided? Be specific — include code, config, or schema where helpful.]

## Consequences
**Positive**
- [benefit]

**Negative / trade-offs**
- [cost or constraint]

## Action Items
- [ ] [concrete next step]
```
