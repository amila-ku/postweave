# ADR-002: CI/CD Pipeline Design

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Critical — was entirely absent from original plan

---

## Context

The original CLAUDE.md defined code quality gates (ruff, mypy, pytest, pre-commit) but had no CI/CD pipeline. Without a pipeline, quality gates are voluntary and will be skipped under deadline pressure. There was also no defined path from a merged PR to a running production environment.

Additionally, social platform OAuth review processes (especially TikTok and Meta app review) require a publicly accessible callback URL, which requires a staging environment to exist before development is complete.

## Decision

Use **GitHub Actions** as the CI/CD platform. Three environments are defined:

| Environment | Trigger | Purpose |
|---|---|---|
| `local` | Developer machine | Docker Compose, sandbox OAuth credentials |
| `staging` | Push to `develop` | Mirrors production, sandbox OAuth credentials, public URL for platform app review |
| `production` | Push to `main` (after manual approval gate) | Live credentials, real users |

### Pipeline stages (run on every PR and push)

```
1. lint          → ruff check, ruff format --check, next lint, tsc --noEmit
2. security      → pip-audit, npm audit --audit-level=high, gitleaks
3. unit-tests    → pytest tests/unit (no DB), vitest run
4. integration   → docker compose up (postgres, redis) → pytest tests/integration
5. build         → docker build backend, next build frontend
6. e2e           → playwright test (against built containers)
7. deploy-staging  → (develop branch only) deploy to staging
8. deploy-prod     → (main branch only, manual approval) deploy to production
```

### Deployment target

Containerised deployment: Docker images pushed to a container registry (GitHub Container Registry). Deployed via:
- **Short term:** Docker Compose on a single VM (staging and production on separate VMs).
- **Long term:** Kubernetes (see `infra/k8s/`).

### Environment promotion

```
feature/* → PR → develop → [auto-deploy staging] → PR → main → [manual approval] → production
```

### Environment variable management

- Local: `.env` file (gitignored).
- Staging/Production: GitHub Actions secrets, injected at deploy time.
- Never commit `.env` files. The `.env.example` is the source of truth for required vars.

### Database migration in pipeline

Integration tests run `alembic upgrade head` against a test DB spun up in Docker. Staging deployment runs `alembic upgrade head` before starting the new app container. Production deployments run migrations as a pre-deploy job before traffic switches.

## Consequences

**Positive**
- Quality gates are enforced automatically — no manual discipline required.
- Every PR is validated against a real DB and real container build.
- Staging provides a public URL for social platform sandbox app review.

**Negative / trade-offs**
- Pipeline setup time (~1 day) must be treated as Phase 1 work, not deferred.
- Integration test suite requires Docker in CI (available on GitHub Actions standard runners).
- Manual approval gate on production adds a step but prevents accidental deploys.

## Action items before Phase 1 code starts

- [ ] Create `.github/workflows/ci.yml` with all stages above.
- [ ] Create `.github/workflows/deploy-staging.yml`.
- [ ] Create `.github/workflows/deploy-production.yml` with manual approval environment.
- [ ] Provision staging VM/container host.
- [ ] Register staging OAuth callback URLs with all four social platforms.
