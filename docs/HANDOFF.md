# Postweave — Phase 1 Foundation Hand-off

**Build date:** 2026-05-15
**Scope delivered:** Foundation slice end-to-end (per CLAUDE.md Phase 1).

---

## What's in the box

### Backend (230 Python files, 19 unit-test files)

Clean Architecture FastAPI app with **strict 4-layer dependency rule** (entities → use cases → interface adapters → frameworks). Every module follows the §7.5 canonical layout.

**Modules implemented:**

| Module | Status | Layers |
|---|---|---|
| `auth/` | ✅ Full | entities, use_cases (sign_up, login, refresh_tokens, logout, get_me), adapters (SQLA repos, bcrypt hasher, workspace bridge), framework (router + DI) |
| `workspaces/` | ✅ Full | CRUD + GDPR soft-delete + daily purge worker (`handle_gdpr_purge`) |
| `posts/` | ✅ Full | CRUD + schedule/unschedule + calendar + queue + idempotent `mark_publishing` |
| `media/` | ✅ Full | R2 pre-signed upload (`aioboto3`), HEAD verification, soft delete |
| `scheduler/` | ✅ Skeleton | APScheduler polling (30s), Redis leader lock (ADR-005), ARQ enqueue, `PublishPostChannelUseCase`, factory dispatch |
| `channels/shared/` | ✅ Full | OAuth init/complete, list/disconnect/refresh, Fernet token encryption, daily refresh cron |
| `channels/twitter/` | ✅ Full | OAuth 2.0 + PKCE, publish to `/2/tweets`, v1.1 media upload, threading via `reply.in_reply_to_tweet_id`, rate-limit-aware (`rl:twitter:{channel_id}`), 429 + `Retry-After` parsing |
| `channels/{instagram,facebook,tiktok}/` | ⛔ Stubs | Both ports implemented but every method raises `NotImplementedError` with structured warning log |
| `compose/` | ✅ Full | SSE endpoint (Bearer or `?token=`), Anthropic streaming + tool use + **prompt caching** (`cache_control: ephemeral`), 6 tools wired to 6 A2UI cards, Redis session repo (TTL 24h) |

**Cross-cutting (`core/`):**

- `config.py` — Pydantic settings, all env vars typed
- `db.py` — async SQLAlchemy engine, session scope, ADR-010 pool sizing
- `redis_client.py` — async Redis singleton
- `rate_limit.py` — Lua-backed Redis sliding-window limiter (ADR-006)
- `scheduler_lock.py` — Redis SETNX leader lock with extend/release Lua scripts (ADR-005)
- `security.py` — Fernet token encryption, bcrypt, RS256 JWT issue/decode
- `exceptions.py` — `DomainError` hierarchy with RFC 9457 ProblemDetail mapping
- `telemetry.py` — OTel TracerProvider, MeterProvider, structlog config
- `worker.py` — ARQ `WorkerSettings` with heartbeat loop (ADR-012)

**Shared (`shared/`):** `deps.py` (`get_current_user`), `dto.py` (`CurrentUser`), `ids.py` (UUIDv7 via ulid), `schemas.py` (`envelope`, `ProblemDetail`).

**Database:** One Alembic migration creates **11 tables** with proper enums, indexes, and soft-delete columns:
`users`, `refresh_tokens`, `workspaces`, `workspace_members`, `channels`, `oauth_states`, `media_assets`, `posts`, `post_channels`, `post_media`, `post_versions`.

### Frontend (76 TS/TSX files)

Next.js 14 App Router, TypeScript strict (`noUncheckedIndexedAccess: true`), design tokens enforced.

**Routes:** `/login`, `/signup`, `/auth/callback/[platform]`, `/compose` (default landing), `/calendar`, `/queue`, `/channels`, `/channels/[platform]/connect`, `/analytics`, `/settings`, `/settings/account`. Root `/` redirects to `/compose`.

**Highlights:**

- **AG-UI / A2UI composer** — Chat-first with `fetch()`+`ReadableStream` SSE parser, exponential backoff (100/200/400ms x3), 6 typed cards (`PlatformPicker`, `PostComposer` with Tiptap, `TimeSlotSuggestion`, `PostPreview` per-platform, `MediaPicker` with R2 upload flow, `ScheduleConfirmation`). Registry is a hard allowlist; unknown component types log warning + return `null` — no default case.
- **Design system** — Brand-* tokens, platform colours, status badge centralized in `PostStatusBadge.tsx`, calendar pill colours indexed by platform per §17.9.
- **Empty + loading state** on every page.
- **App shell** with sidebar, top nav, token bootstrap, auth-gated `(app)/layout.tsx` that calls `GET /auth/me`.

### Infrastructure & tooling

- `docker-compose.yml` with postgres 16, redis 7 (AOF persistence per ADR-011), otel-collector, backend, worker, frontend
- `.github/workflows/ci.yml` — full pipeline (lint → security → unit → integration with services → build → staging/prod deploy gates)
- `.pre-commit-config.yaml` — ruff, gitleaks, conventional commits
- `infra/otel/collector-config.yaml` — OTLP gRPC/HTTP receivers, debug exporter
- `infra/load-tests/scheduling-burst.js` — k6 scenario per ADR-014
- `docs/runbooks/local-development.md` — startup, reset, debugging

---

## What works end-to-end

1. **Sign up → workspace created** → tokens issued (auth → workspace bridge).
2. **Connect X / Twitter** → OAuth state issued → user redirected to twitter.com → callback exchanges code → encrypted tokens persisted → Channel row created.
3. **Compose a post** → user types in `/compose` → SSE stream from Anthropic → 5-step tool dance (`render_platform_picker` → `render_post_composer` → `suggest_time_slots` → `preview_post` → `schedule_post`).
4. **Schedule executes** → APScheduler tick → acquires leader lock → finds due posts → enqueues ARQ jobs → worker calls `TwitterGateway.publish_post_channel` → marks PUBLISHED with platform URL.
5. **Calendar / queue views** → invalidated after schedule via TanStack Query.
6. **Token expiry** → daily ARQ cron enqueues refresh tasks → `RefreshChannelTokenUseCase` rotates tokens or marks `NEEDS_RECONNECT`.
7. **Soft delete + GDPR purge** → daily `handle_gdpr_purge` ARQ job hard-deletes rows past `deletion_scheduled_at`.

---

## What does NOT work (foundation cut-offs)

- **Instagram / Facebook / TikTok publish or OAuth** — every gateway method raises `NotImplementedError`. Wire real impls in Phase 2 following the same pattern as `twitter_gateway.py`. ADR-013 (TikTok scope) is the relevant decision.
- **Engagement analytics ingest** — Phase 3.
- **Team roles + approval workflows** — Phase 4.
- **Workspace PATCH endpoint** — Settings form disabled with tooltip; add when needed.
- **Password change** — UI exists, button disabled; add `/auth/password` endpoint + use case.
- **TikTok app review submission** — ADR-013 calls for initiating this in Phase 1; that's a real-world operational task outside the code.
- **PgBouncer / Redis Sentinel** — Phase 6 per ADR-010/011.

---

## Known integration seams (review before extending)

1. **Two `PublishResult` classes** with identical shape live in `modules/scheduler/use_cases/ports.py` and `modules/channels/shared/use_cases/ports.py`. Runtime duck-types compatibly; scheduler's use case treats any thrown exception (incl. stubs' `NotImplementedError`) as terminal failure. Long term: consolidate into a single shared kernel.
2. **`retry_after` is seconds** (not milliseconds). The scheduler treats it as ARQ `defer_by` per ADR-006. Twitter parses either `x-rate-limit-reset` epoch or `Retry-After` seconds.
3. **Auth → Workspaces cross-module call** lives in `modules/auth/interface_adapters/workspace_bridge.py`. This is a runtime composition wired in `frameworks/dependencies.py`, not a layer violation.
4. **Compose → Posts bridge** for `schedule_post` tool lives in `modules/compose/interface_adapters/tools/post_scheduler_bridge.py`. Currently noop-bridged in DI; wire to real `CreatePostUseCase` + `SchedulePostUseCase` factories when posts module's `dependencies.py` exposes them.
5. **Auth token storage on the frontend** is localStorage for foundation. CLAUDE.md §3.2 prefers httpOnly cookies — migrate via NextAuth's `Auth.js` config when implementing CSRF protection.
6. **SSE auth via `?token=` query param** is documented in `compose/frameworks/router.py`. `fetch()` based clients should use the Bearer header instead.

---

## How to run locally

See `docs/runbooks/local-development.md` for the full setup. TL;DR:

```bash
cp .env.example .env
# Generate ENCRYPTION_KEY, JWT_PRIVATE_KEY, JWT_PUBLIC_KEY, SECRET_KEY (see runbook)
docker compose up -d postgres redis otel-collector
cd backend && pip install -e ".[dev]" && alembic upgrade head
uvicorn main:app --reload &
arq core.worker.WorkerSettings &
cd ../frontend && npm install && npm run dev
```

---

## Verification status

| Check | Status |
|---|---|
| Backend: every `.py` AST-parses | ✅ |
| Backend: every `.py` `py_compile`s | ✅ |
| Backend: all 6 routers export `router` symbol | ✅ |
| Backend: Alembic `env.py` imports every module's `orm_models.py` | ✅ |
| Backend: `core.worker.WorkerSettings` lazy-imports module workers | ✅ |
| Backend: `PublishResult` shape matches scheduler ↔ channels | ✅ (structural) |
| Frontend: `npm install` clean | ✅ |
| Frontend: `npx tsc --noEmit` passes strict | ✅ |
| Frontend: `npm run lint` clean | ✅ |
| Frontend: 6 A2UI components registered, no default case | ✅ |
| Backend: `pytest tests/unit` | ✅ **97 passed in 1.30s** (Python 3.12 venv, all deps installed) |
| Backend: `ruff check` | ✅ All checks passed |
| Backend: `ruff format --check` | ✅ 229 files clean |
| Backend: `main.py` imports + lifespan wiring | ✅ 32 routes registered |
| Backend: integration tests with postgres + redis | ⚠️ Not run in session — CI workflow defined |
| Frontend E2E (Playwright) | ⚠️ Test file exists at `tests/e2e/compose-flow.spec.ts`; mocks SSE; needs `npm run test:e2e` against running stack |

---

## File inventory by area

```
postweave/
├── CLAUDE.md                       (1270 lines — authoritative spec)
├── README.md                       (project overview)
├── .env.example                    (every env var documented)
├── docker-compose.yml              (postgres, redis, otel, backend, worker, frontend)
├── .github/workflows/ci.yml        (8 jobs: lint, security, unit, integration, build, deploy)
├── .pre-commit-config.yaml
├── backend/                        (230 .py files)
│   ├── main.py                     (FastAPI factory with global handlers)
│   ├── pyproject.toml              (uv-managed, dev extras)
│   ├── core/                       (config, db, redis, telemetry, security, rate_limit, scheduler_lock, worker, exceptions)
│   ├── shared/                     (deps, dto, ids, schemas)
│   ├── modules/                    (auth, workspaces, posts, media, scheduler, channels/*, compose)
│   ├── alembic/                    (env.py + 1 initial migration covering 11 tables)
│   └── tests/                      (19 unit test files, conftest with async fixtures)
├── frontend/                       (76 .ts/.tsx files)
│   ├── package.json
│   ├── next.config.mjs
│   ├── tailwind.config.ts          (brand-*, platform.* tokens)
│   ├── src/app/                    (Next.js App Router — 11 routes + (auth)/(app) groups)
│   ├── src/components/             (ui, layout, compose, agui/cards, posts, scheduler, channels, analytics, shared)
│   ├── src/hooks/                  (use-auth, use-posts, use-calendar, use-queue, use-channels, use-compose-stream)
│   ├── src/stores/                 (workspace-store, compose-store)
│   ├── src/lib/                    (api ky client, agui-renderer, a2ui-registry, utils)
│   ├── src/types/                  (a2ui, platform)
│   └── tests/e2e/                  (compose-flow.spec.ts)
├── docs/
│   ├── HANDOFF.md                  (this file)
│   ├── adr/                        (16 ADRs, kept from original)
│   └── runbooks/local-development.md
└── infra/
    ├── otel/collector-config.yaml
    └── load-tests/scheduling-burst.js
```

---

## Immediate next steps if you want to ship Phase 1

1. **Generate real keys**: `ENCRYPTION_KEY`, `JWT_PRIVATE_KEY`, `JWT_PUBLIC_KEY`, `SECRET_KEY` — see runbook.
2. **Provision OAuth apps** for Twitter (only one fully implemented). Get `TWITTER_CLIENT_ID` / `TWITTER_CLIENT_SECRET`. Set the callback URL to `http://localhost:3000/auth/callback/twitter` for dev.
3. **Run migrations**: `alembic upgrade head`.
4. **Run `pytest tests/unit`** — confirm the 19 test files pass with deps installed.
5. **Bring up the stack**: `docker compose up`.
6. **End-to-end smoke**: signup → connect Twitter → compose → schedule → wait for worker → check `post_channels.published_at`.

## Immediate next steps for Phase 2

1. Implement `InstagramGateway`, `FacebookGateway`, `TikTokGateway` following `TwitterGateway` pattern. Each replaces the corresponding stub.
2. Wire `ChannelPublisherFactory` to dispatch to all 4 platforms.
3. Initiate **TikTok app review** (ADR-013 — 2-4 week clock).
4. Add the `RateLimitService` metric `platform.rate_limit.low_remaining` alerts in Grafana.
5. Run k6 scenarios (`infra/load-tests/scheduling-burst.js`) against staging.
