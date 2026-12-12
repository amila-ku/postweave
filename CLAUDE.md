# CLAUDE.md — SocialScheduler Platform

> Agent instructions for Claude Code. Read this file fully before taking any action.
> Re-read relevant sections when switching between frontend, backend, or infrastructure work.

---

## 1. Project Overview

**Product:** A production-ready social media posting and scheduling platform (comparable to Postiz).  
**Integrations (Phase 1):** Instagram, Facebook, TikTok, X (Twitter).  
**Stack:** Next.js 14 (App Router) · FastAPI (Python 3.12) · PostgreSQL · Redis · ARQ (async Redis Queue) · OpenTelemetry · Cloudflare R2 (media).  
**Backend Architecture:** Clean Architecture (Uncle Bob) — strict Dependency Rule enforced. See §7.  
**ADRs:** All architecture decisions live in `docs/adr/`. Read relevant ADRs before implementing any feature. Decisions recorded: [001 Clean Architecture](docs/adr/001-clean-architecture.md) · [002 CI/CD](docs/adr/002-cicd-pipeline.md) · [003 Auth/JWT](docs/adr/003-authentication-strategy.md) · [004 Media/R2](docs/adr/004-media-storage.md) · [005 Scheduler Locking](docs/adr/005-scheduler-distributed-locking.md) · [006 Rate Limits](docs/adr/006-rate-limit-strategy.md) · [007 Token Refresh](docs/adr/007-token-refresh-scheduling.md) · [008 Timezones](docs/adr/008-timezone-handling.md) · [009 GDPR](docs/adr/009-gdpr-data-deletion.md) · [010 DB Pooling](docs/adr/010-database-connection-pooling.md) · [011 Redis](docs/adr/011-redis-persistence.md) · [012 Worker Health](docs/adr/012-worker-health-monitoring.md) · [013 TikTok](docs/adr/013-tiktok-integration-scope.md) · [014 Load Testing](docs/adr/014-load-testing-strategy.md) · [015 Conversational UI & AG-UI](docs/adr/015-conversational-ui-agui.md) · [016 Post for Me Provider](docs/adr/016-postforme-provider.md).

---

## 2. Repository Structure

```
/
├── CLAUDE.md                  # This file
├── docker-compose.yml         # Local dev: postgres, redis, otel-collector
├── docker-compose.prod.yml    # Production overrides
├── .env.example               # All required env vars documented here
│
├── frontend/                  # Next.js application
│   ├── src/
│   │   ├── app/                        # App Router pages & layouts
│   │   │   ├── (auth)/                 # Login, signup, OAuth callback
│   │   │   ├── (app)/                  # Protected shell layout
│   │   │   │   ├── compose/            # Conversational post creator (default)
│   │   │   │   ├── calendar/           # Scheduling calendar view
│   │   │   │   ├── queue/              # Upcoming post queue
│   │   │   │   ├── analytics/          # Engagement dashboard
│   │   │   │   ├── channels/           # Connected accounts management
│   │   │   │   └── settings/           # Workspace and account settings
│   │   │   └── layout.tsx
│   │   ├── components/                 # UI components (see §6)
│   │   │   ├── ui/                     # shadcn/ui primitives
│   │   │   ├── layout/                 # AppShell, Sidebar, TopNav
│   │   │   ├── compose/                # ConversationalComposer + chat components
│   │   │   ├── agui/                   # AG-UI renderer + A2UI component catalog
│   │   │   ├── posts/                  # PostCard, PostStatusBadge, PostPreview
│   │   │   ├── scheduler/              # CalendarView, TimeSlotPicker, QueueList
│   │   │   ├── channels/               # ChannelCard, ChannelConnectButton
│   │   │   ├── analytics/              # MetricsCard, EngagementChart
│   │   │   └── shared/                 # ErrorBoundary, EmptyState, LoadingSpinner
│   │   ├── hooks/                      # TanStack Query + SSE hooks
│   │   │   ├── use-compose-stream.ts   # AG-UI SSE event consumer
│   │   │   ├── use-posts.ts
│   │   │   ├── use-calendar.ts
│   │   │   └── use-channels.ts
│   │   ├── lib/
│   │   │   ├── api.ts                  # ky HTTP client instance
│   │   │   ├── agui-renderer.ts        # AG-UI event dispatcher
│   │   │   └── a2ui-registry.ts        # A2UI component allowlist
│   │   ├── stores/                     # Zustand — UI state only
│   │   │   ├── compose-store.ts        # Active compose session state
│   │   │   └── workspace-store.ts      # Active workspace, sidebar state
│   │   └── types/                      # TypeScript types + A2UI schemas
│   ├── public/
│   ├── next.config.ts
│   ├── tailwind.config.ts              # Design tokens (see §17)
│   └── package.json
│
├── backend/                   # FastAPI modularised monolith (Clean Architecture)
│   ├── main.py                # App factory, lifespan, DI wiring
│   ├── core/                  # Cross-cutting infrastructure (outermost layer)
│   ├── modules/               # Feature slices — each follows CA layers (see §7)
│   │   ├── auth/
│   │   ├── workspaces/
│   │   ├── posts/
│   │   ├── scheduler/
│   │   ├── media/
│   │   ├── analytics/
│   │   └── channels/          # One sub-package per social platform
│   │       ├── instagram/
│   │       ├── facebook/
│   │       ├── tiktok/
│   │       └── twitter/
│   ├── shared/                # DTOs, exceptions, base classes
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   └── e2e/
│   ├── alembic/               # DB migrations
│   ├── pyproject.toml
│   └── Dockerfile
│
├── infra/                     # IaC (Terraform or Pulumi)
│   ├── otel/                  # OpenTelemetry Collector config
│   └── k8s/                   # Kubernetes manifests (optional)
│
└── docs/
    ├── adr/                   # Architecture Decision Records
    ├── api/                   # OpenAPI specs (auto-generated)
    └── runbooks/
```

---

## 3. Non-Negotiable Engineering Rules

These apply to **every** file you create or modify. Violations must be fixed before marking a task done.

### 3.1 General
- Never hard-code secrets, API keys, tokens, or credentials. Use environment variables accessed via `core/config.py` (Pydantic `BaseSettings`).
- Every public function and class must have a docstring.
- No `TODO` left in committed code unless it has a linked issue number: `# TODO(#123): ...`
- All code must pass linting and type-checking before being considered complete (see §11).

### 3.2 Security
- Input validation on every API endpoint using Pydantic models — never trust raw request data.
- OAuth tokens stored encrypted at rest (use `cryptography` Fernet, key from env).
- Rate-limit all public and OAuth callback endpoints.
- CORS: explicit allowlist only. No wildcard origins in production.
- Dependency pinning: use `uv lock` (backend) and `package-lock.json` (frontend).
- Run `pip-audit` / `npm audit` as part of CI — block merges on HIGH/CRITICAL vulnerabilities.

### 3.3 Error Handling
- Backend: never let unhandled exceptions reach the client. All exceptions must map to structured `ProblemDetail` (RFC 9457) responses via global exception handlers.
- Frontend: all data-fetching components must have error boundaries and loading states.
- Never swallow exceptions silently (`except: pass` is forbidden).

### 3.4 Observability (OpenTelemetry — mandatory)
- Every new module must instrument traces, metrics, and logs via `core/telemetry.py`.
- Use structured logging (JSON in production) — no bare `print()` statements.
- Key spans to instrument: HTTP requests/responses, DB queries, external API calls, queue operations.
- Add custom metrics for business events: `posts.scheduled`, `posts.published`, `posts.failed`, `oauth.connected`.

---

## 4. Development Workflow

### 4.1 Branch Strategy
```
main          → production-ready, protected
develop       → integration branch
feature/*     → new features (branch from develop)
fix/*         → bug fixes
chore/*       → deps, tooling, docs
```

### 4.2 Commit Messages (Conventional Commits)
```
feat(scheduler): add cron-based retry for failed posts
fix(auth): handle expired refresh token gracefully
chore(deps): bump fastapi to 0.115.x
test(posts): add integration tests for draft creation
docs(adr): record decision to adopt clean architecture pattern
```

### 4.3 PR Checklist (enforce via PR template)
- [ ] Tests added/updated for all changed behaviour
- [ ] OpenTelemetry instrumentation added for new code paths (§9.2 checklist)
- [ ] `.env.example` updated if new env vars introduced
- [ ] Migration script added for schema changes — `downgrade()` function verified
- [ ] New user-content tables include `deleted_at` and `deletion_scheduled_at` (ADR-009)
- [ ] All `scheduled_at` fields are UTC-aware `datetime` — no naive datetimes (ADR-008)
- [ ] API docs (OpenAPI) regenerated if endpoints changed
- [ ] `npm audit` / `pip-audit` clean
- [ ] New social platform API calls go through `RateLimitService` (ADR-006)
- [ ] ADR created/updated if an architectural decision was made
- [ ] New AG-UI components registered in `A2uiRegistry.tsx` — no catch-all handlers (§16)
- [ ] All interactive UI elements have correct ARIA roles and labels (§6.2)
- [ ] New pages added to page inventory in §18
- [ ] Only design token Tailwind classes used — no hardcoded colours or arbitrary values (§17)
- [ ] Empty state and loading skeleton implemented for any new data surface (§18.2, §18.3)

---

## 5. Environment Setup

```bash
# 1. Copy and fill env vars
cp .env.example .env

# 2. Start infrastructure
docker compose up -d postgres redis otel-collector

# 3. Backend
cd backend
uv venv && source .venv/bin/activate
uv sync
alembic upgrade head
uvicorn main:app --reload --port 8000

# 4. Frontend
cd frontend
npm ci
npm run dev   # http://localhost:3000
```

### Required Environment Variables (document ALL in .env.example)
```
# Database
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/socialscheduler

# Redis
REDIS_URL=redis://localhost:6379/0

# Security
SECRET_KEY=                     # 32+ byte random hex
ENCRYPTION_KEY=                 # Fernet key for OAuth tokens

# OpenTelemetry
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
OTEL_SERVICE_NAME=socialscheduler-api

# Social Platform OAuth (all required, even if unused in dev)
INSTAGRAM_APP_ID=
INSTAGRAM_APP_SECRET=
FACEBOOK_APP_ID=
FACEBOOK_APP_SECRET=
TIKTOK_CLIENT_KEY=
TIKTOK_CLIENT_SECRET=
TWITTER_CLIENT_ID=
TWITTER_CLIENT_SECRET=
TWITTER_CALLBACK_URL=

# Authentication (ADR-003)
JWT_PRIVATE_KEY=             # RS256 PEM private key (base64-encoded)
JWT_PUBLIC_KEY=              # RS256 PEM public key (base64-encoded)
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRE_DAYS=7

# Media Storage — Cloudflare R2 (ADR-004)
R2_ACCOUNT_ID=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_BUCKET_NAME=socialscheduler-media
R2_PUBLIC_CDN_URL=https://media.yourdomain.com

# Database pool (ADR-010)
DB_POOL_SIZE=12
DB_MAX_OVERFLOW=18
DB_POOL_TIMEOUT=30

# Environment
ENVIRONMENT=local            # local | staging | production

# Frontend
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXTAUTH_SECRET=
NEXTAUTH_URL=http://localhost:3000
```

---

## 5b. CI/CD Pipeline

See [ADR-002](docs/adr/002-cicd-pipeline.md) for full rationale.

### Environments

| Environment | Trigger | URL |
|---|---|---|
| `local` | Developer machine | localhost |
| `staging` | Push to `develop` | staging.yourdomain.com |
| `production` | Push to `main` + manual approval | app.yourdomain.com |

### Pipeline stages (GitHub Actions — every PR and push)

```
lint → security-audit → unit-tests → integration-tests → build → e2e → deploy-staging (develop) → deploy-prod (main, manual)
```

- Integration tests spin up Postgres + Redis via Docker Compose in CI.
- Staging auto-deploys on merge to `develop`.
- Production requires manual approval gate.
- Alembic migrations run as a pre-deploy step in both staging and production.
- See `.github/workflows/ci.yml` for the full pipeline definition.

### Staging is Phase 1 scope — required for

- Social platform OAuth sandbox callback URLs (all 4 platforms need a public redirect URI for app review).
- TikTok app review submission (ADR-013 — initiate in Phase 1).
- Integration test runs against real social platform sandbox credentials.

---

## 6. Frontend Architecture (Next.js 14, App Router)

### 6.1 Component Organisation

See §16 for the conversational UI and AG-UI layer. See §17 for the design system tokens.

```
components/
├── ui/                             # shadcn/ui primitives — audit every addition
│   ├── button.tsx
│   ├── input.tsx
│   ├── textarea.tsx
│   ├── badge.tsx
│   ├── dialog.tsx
│   ├── dropdown-menu.tsx
│   ├── tooltip.tsx
│   ├── avatar.tsx
│   └── skeleton.tsx                # Loading skeleton for all data surfaces
│
├── layout/                         # Application shell — never fetch data here
│   ├── AppShell.tsx                # Root layout: Sidebar + main content area
│   ├── Sidebar.tsx                 # Nav links + workspace switcher + channel list
│   ├── TopNav.tsx                  # Page title + actions + user menu
│   └── PageHeader.tsx              # Reusable heading with breadcrumbs
│
├── compose/                        # Conversational post creation (see §16)
│   ├── ConversationalComposer.tsx  # Chat shell — SSE consumer, message list
│   ├── ChatMessage.tsx             # Single message bubble (AI or user)
│   ├── SuggestionChips.tsx         # Quick-start prompt chips
│   └── ChatInputBar.tsx            # Text input + attach + send button
│
├── agui/                           # AG-UI protocol + A2UI component catalog (see §16)
│   ├── AgUiRenderer.tsx            # Dispatches AG-UI events → mounts components
│   ├── A2uiRegistry.tsx            # Allowlisted component map — never add a catch-all
│   ├── cards/
│   │   ├── PlatformPicker.tsx      # Multi-select channel chips
│   │   ├── PostComposer.tsx        # Rich editor + char counter + media + datetime
│   │   ├── TimeSlotSuggestion.tsx  # AI best-time slots with engagement bars
│   │   ├── PostPreview.tsx         # Platform-accurate post preview
│   │   ├── MediaPicker.tsx         # Dropzone + R2 asset browser
│   │   └── ScheduleConfirmation.tsx # Post-schedule summary card
│   └── events/
│       └── agui-event-types.ts     # TypeScript types for all AG-UI event shapes
│
├── posts/                          # Post display components
│   ├── PostCard.tsx                # Calendar/queue post summary card
│   ├── PostStatusBadge.tsx         # Status pill — use this, never inline colours
│   ├── PostPreviewModal.tsx        # Full post detail drawer
│   └── PlatformContentVariant.tsx  # Per-platform content diff view
│
├── scheduler/                      # Calendar and queue views
│   ├── CalendarView.tsx            # FullCalendar wrapper — month/week/day
│   ├── CalendarPostPill.tsx        # Post pill inside calendar cell
│   ├── TimeSlotPicker.tsx          # Time selection with best-time overlay
│   ├── QueueList.tsx               # Ordered upcoming scheduled posts
│   └── QueueItem.tsx               # Single queue item with platform dots + time
│
├── channels/                       # Channel connection and management
│   ├── ChannelCard.tsx             # Connected channel with status + actions
│   ├── ChannelConnectButton.tsx    # OAuth initiation button per platform
│   ├── OAuthCallbackHandler.tsx    # Handles OAuth redirect — shows status
│   └── ChannelStatusAlert.tsx      # NEEDS_RECONNECT banner
│
├── analytics/                      # Engagement data display
│   ├── MetricsCard.tsx             # Single metric (impressions, reach, clicks)
│   ├── EngagementChart.tsx         # Recharts time-series chart
│   └── PlatformBreakdown.tsx       # Stacked bar — engagement by platform
│
└── shared/                         # Cross-cutting UI utilities
    ├── ErrorBoundary.tsx           # React error boundary — wraps all pages
    ├── EmptyState.tsx              # No-data state with CTA (see §18.2)
    ├── LoadingSpinner.tsx          # Full-page load spinner
    ├── ConfirmDialog.tsx           # Destructive action confirmation modal
    └── PlatformIcon.tsx            # Normalised platform icon — always use this
```

### 6.2 Rules
- **Components must be single-responsibility.** If a component exceeds ~200 lines, split it.
- **Data fetching lives in page-level Server Components or TanStack Query hooks** — never inline fetch in UI components.
- **All forms use React Hook Form + Zod** — no uncontrolled inputs, no manual validation.
- **Global state via Zustand** only for UI state (sidebar open, active workspace, compose session). Server state via TanStack Query.
- **Accessibility:** every interactive element needs correct ARIA roles (`role`, `aria-label`, `aria-selected`, `aria-checked`, `aria-expanded`), keyboard navigation, and visible focus rings (`ring-2 ring-brand-400`).
- **Design tokens only:** use Tailwind classes from the design system (§17). No hardcoded hex colours, no arbitrary Tailwind values (`text-[#abc]`), no `purple-*` / `indigo-*` / `violet-*` classes — use `brand-*` instead.
- **AG-UI components** (`components/agui/cards/`) are mounted dynamically by `AgUiRenderer`. They must: accept typed props from A2UI JSON, emit events via `onEvent` callback, never fetch data internally.
- **A2UI security:** `A2uiRegistry.tsx` is a hard allowlist. Unknown `type` values must be rejected and logged — never rendered. Never add a default/catch-all handler.
- **SSE streaming states:** `ConversationalComposer` must handle: typing indicator on `RUN_STARTED`, text streaming on `TEXT_MESSAGE_CONTENT`, component mount on `TOOL_CALL_START`, state update on `STATE_DELTA`, action enable on `RUN_FINISHED`, error display on `RUN_ERROR`.
- **Calendar cache:** after any post create/update/delete, call `queryClient.invalidateQueries(['calendar'])` and `queryClient.invalidateQueries(['queue'])`. Stale time: 30 seconds.
- **Empty and loading states:** every page must have both. Use `EmptyState.tsx` and `Skeleton` — never a blank white area.
- **Library vetting before adding a dependency:**
  1. Check last publish date (reject if >12 months stale for non-utilities).
  2. Check weekly downloads and GitHub stars.
  3. Run `npm audit` after install.
  4. Prefer packages with TypeScript types bundled.

### 6.3 Approved Core Libraries
| Purpose | Library | Notes |
|---|---|---|
| UI primitives | shadcn/ui + Radix UI | Audit each component added |
| Styling | Tailwind CSS v3 | No arbitrary values in production code |
| State (server) | TanStack Query v5 | |
| State (client) | Zustand v4 | |
| Forms | React Hook Form + Zod | |
| Rich text editor | Tiptap | For post composer |
| Calendar | FullCalendar | For scheduling view |
| Charts | Recharts | For analytics |
| Date/time | date-fns + date-fns-tz | Never moment.js. date-fns-tz required for timezone-aware display (ADR-008) |
| Auth | NextAuth.js v5 | |
| HTTP client | ky | Lightweight, typed |
| Drag and drop | dnd-kit | |
| Image upload | react-dropzone | |
| AG-UI client | @ag-ui/client | SSE event parsing and dispatch |
| AG-UI React | @ag-ui/react | React hooks for AG-UI event streams |
| JSON Patch | fast-json-patch | RFC 6902 state delta application for STATE_DELTA events |
| SSE (backend) | sse-starlette | FastAPI SSE streaming for /compose/stream endpoint |

---

## 7. Backend Architecture (FastAPI, Clean Architecture)

Reference: https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html

### 7.1 The Dependency Rule — The Single Most Important Rule

> *Source code dependencies can only point inwards.*

Nothing in an inner circle may know anything about something in an outer circle. This is enforced strictly:

```
   ┌─────────────────────────────────────────┐
   │  4. Frameworks & Drivers (outermost)    │  FastAPI routers, SQLAlchemy ORM models,
   │  ┌───────────────────────────────────┐  │  httpx clients, ARQ workers, Redis
   │  │  3. Interface Adapters            │  │  Controllers, Presenters, Repository impls,
   │  │  ┌─────────────────────────────┐  │  │  API Gateway adapters, ORM↔Entity mappers
   │  │  │  2. Use Cases               │  │  │  Application-specific business rules,
   │  │  │  ┌───────────────────────┐  │  │  │  orchestrate Entities, define I/O ports
   │  │  │  │  1. Entities          │  │  │  │  Enterprise business rules, domain objects,
   │  │  │  │  (innermost)          │  │  │  │  value objects — zero dependencies
   │  │  │  └───────────────────────┘  │  │  │
   │  │  └─────────────────────────────┘  │  │
   │  └───────────────────────────────────┘  │
   └─────────────────────────────────────────┘
   Dependency arrows: 4→3→2→1 only. Never outward.
```

### 7.2 Layer Definitions and Rules

#### Layer 1 — Entities (`modules/<name>/entities/`)
- Pure Python dataclasses or Pydantic models with **no imports from layers 2, 3, or 4**.
- No SQLAlchemy, no FastAPI, no httpx — ever.
- Contains: domain objects, value objects, domain-level exceptions, domain events.
- These are the highest-level policies — the last things that should ever change.

```python
# modules/posts/entities/post.py  ✅ CORRECT
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import UUID

class PostStatus(Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    FAILED = "failed"

@dataclass
class Post:
    id: UUID
    workspace_id: UUID
    content: str
    status: PostStatus
    scheduled_at: datetime | None = None

    def schedule(self, at: datetime) -> None:
        if self.status != PostStatus.DRAFT:
            raise PostNotDraftError(self.id)
        self.scheduled_at = at
        self.status = PostStatus.SCHEDULED
```

#### Layer 2 — Use Cases (`modules/<name>/use_cases/`)
- Contains application-specific business rules.
- Orchestrates Entities to fulfil a single use-case goal.
- Defines **output port interfaces** (Abstract Base Classes) that layer 3 must implement — this is how the Dependency Rule is preserved when a use case needs to call outward (e.g. save to DB, send notification).
- Input/output data travels as simple **DTOs** (plain dataclasses or Pydantic models), never as Entities or ORM rows.
- No imports from layers 3 or 4.

```python
# modules/posts/use_cases/schedule_post.py  ✅ CORRECT
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from ..entities.post import Post, PostStatus

# Output port — defined here in layer 2, implemented in layer 3
class PostRepository(ABC):
    @abstractmethod
    async def get_by_id(self, post_id: UUID) -> Post | None: ...
    @abstractmethod
    async def save(self, post: Post) -> None: ...

@dataclass
class SchedulePostInput:
    post_id: UUID
    scheduled_at: datetime
    requested_by: UUID

@dataclass
class SchedulePostOutput:
    post_id: UUID
    scheduled_at: datetime

class SchedulePostUseCase:
    def __init__(self, post_repo: PostRepository) -> None:
        self._repo = post_repo   # injected — always the abstract interface

    async def execute(self, input_dto: SchedulePostInput) -> SchedulePostOutput:
        post = await self._repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(input_dto.post_id)
        post.schedule(input_dto.scheduled_at)
        await self._repo.save(post)
        return SchedulePostOutput(post_id=post.id, scheduled_at=post.scheduled_at)
```

#### Layer 3 — Interface Adapters (`modules/<name>/interface_adapters/`)
Converts data between the format convenient for use cases/entities and the format needed by external agencies (DB, HTTP, queues). Contains:

- **Controllers** (`controllers.py`): receive HTTP request data, validate, build input DTOs, call use case, return output.
- **Presenters** (`presenters.py`): transform use case output DTOs into HTTP response schemas.
- **Repository implementations** (`repositories.py`): implement the `PostRepository` ABC from layer 2 using SQLAlchemy (layer 4). Maps ORM rows ↔ domain Entities.
- **Gateway adapters** (`gateways.py`): implement outbound service interfaces (e.g. `ChannelPublisher` ABC) using httpx (layer 4).

```python
# modules/posts/interface_adapters/repositories.py  ✅ CORRECT
from ..use_cases.schedule_post import PostRepository
from ..entities.post import Post
from ..frameworks.orm_models import PostORM   # allowed: adapter → framework

class SQLAlchemyPostRepository(PostRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, post_id: UUID) -> Post | None:
        orm = await self._session.get(PostORM, post_id)
        return self._to_entity(orm) if orm else None

    async def save(self, post: Post) -> None:
        orm = await self._session.merge(self._to_orm(post))
        await self._session.flush()

    def _to_entity(self, orm: PostORM) -> Post: ...   # ORM → pure domain entity
    def _to_orm(self, entity: Post) -> PostORM: ...   # domain entity → ORM row
```

#### Layer 4 — Frameworks & Drivers (`modules/<name>/frameworks/`)
The outermost layer. Glue code only. Contains:

- `orm_models.py` — SQLAlchemy declarative models (completely separate from domain Entities).
- `router.py` — FastAPI `APIRouter`. Thin: validate request → instantiate use case with concrete adapters (via DI) → call controller → return response. Zero business logic.
- `dependencies.py` — FastAPI `Depends()` functions that wire concrete adapters into use cases.
- `worker.py` — ARQ job handlers that call use cases.

```python
# modules/posts/frameworks/router.py  ✅ CORRECT — thin glue only
from fastapi import APIRouter, Depends
from .dependencies import get_schedule_post_use_case
from ..interface_adapters.controllers import SchedulePostController
from ..interface_adapters.presenters import SchedulePostPresenter

router = APIRouter(prefix="/posts", tags=["posts"])

@router.post("/{post_id}/schedule", response_model=SchedulePostResponse)
async def schedule_post(
    post_id: UUID,
    body: SchedulePostRequest,
    use_case = Depends(get_schedule_post_use_case),
):
    controller = SchedulePostController(use_case)
    output = await controller.handle(post_id, body)
    return SchedulePostPresenter.to_response(output)
```

### 7.3 The Dependency Inversion Principle at Boundaries

When a use case needs to call outward (e.g. to save data), it defines an abstract interface (output port) in layer 2. The concrete implementation lives in layer 3. FastAPI's `Depends()` injects the concrete class at runtime. This preserves the inward-only dependency rule.

```
Use Case (layer 2) defines:   class PostRepository(ABC)
Repository impl (layer 3):    class SQLAlchemyPostRepository(PostRepository)
DI wiring (layer 4):          Depends(get_post_repository) → SQLAlchemyPostRepository
```

**Never** import a layer-3 or layer-4 class inside a layer-1 or layer-2 file. If you find yourself wanting to do this, you need to create an abstract interface in layer 2 and inject the concrete implementation.

### 7.4 Crossing Boundaries — What Data Is Allowed

| Crossing | Allowed data types | Forbidden |
|---|---|---|
| Layer 4 → Layer 3 | Raw HTTP request models, ORM rows | — |
| Layer 3 → Layer 2 | Input DTOs (plain dataclasses/Pydantic) | ORM models, HTTP request objects |
| Layer 2 → Layer 1 | Entity method calls, value objects | DTOs, ORM models |
| Layer 2 → Layer 3 (via output port) | Output DTOs | Entities, ORM models |
| Layer 3 → Layer 4 | ORM models, raw SQL | Entities, DTOs |

### 7.5 Module Folder Layout (canonical — every module must match this)

```
modules/posts/
├── entities/
│   ├── __init__.py
│   ├── post.py               # Post entity, PostStatus, value objects
│   └── exceptions.py         # PostNotFoundError, PostNotDraftError, etc.
│
├── use_cases/
│   ├── __init__.py
│   ├── ports.py              # Abstract output ports (PostRepository, NotificationPort…)
│   ├── create_post.py        # One file per use case
│   ├── schedule_post.py
│   ├── publish_post.py
│   └── get_post.py
│
├── interface_adapters/
│   ├── __init__.py
│   ├── controllers.py        # Translate HTTP input → use case input DTOs
│   ├── presenters.py         # Translate use case output DTOs → HTTP response schemas
│   ├── repositories.py       # SQLAlchemy implementations of repo ports
│   └── gateways.py           # httpx implementations of external service ports
│
└── frameworks/
    ├── __init__.py
    ├── orm_models.py         # SQLAlchemy ORM models (not domain entities)
    ├── router.py             # FastAPI APIRouter — glue only
    ├── dependencies.py       # FastAPI Depends() wiring
    └── worker.py             # ARQ job handlers
```

### 7.6 Social Channel Adapters (Clean Architecture mapping)

Each channel has a use-case-level output port defined in the shared use cases layer:

```python
# shared/use_cases/channel_port.py  (Layer 2 — abstract)
class ChannelPublisherPort(ABC):
    async def publish_post(self, post: PublishablePost, token: OAuthToken) -> PublishResult: ...
    async def refresh_token(self, token: OAuthToken) -> OAuthToken: ...
    async def get_account_info(self, token: OAuthToken) -> AccountInfo: ...
```

Concrete implementations live in **Layer 3** of each channel module:
`modules/channels/instagram/interface_adapters/instagram_gateway.py` → `InstagramGateway(ChannelPublisherPort)`

FastAPI DI wires the correct gateway based on the channel's `platform` field at runtime (Layer 4 `dependencies.py`).

### 7.7 Scheduler Architecture

See [ADR-005](docs/adr/005-scheduler-distributed-locking.md) for the distributed locking design and [ADR-007](docs/adr/007-token-refresh-scheduling.md) for token refresh scheduling.

- Job queue: **ARQ** (async Redis Queue).
- Scheduler: APScheduler polls DB for due posts every 30s (Layer 4 concern), enqueues ARQ jobs.
- **Distributed lock required:** Before enqueuing jobs, the scheduler acquires a Redis SETNX lock (`scheduler:leader_lock`, TTL=45s). Only the lock holder enqueues. Prevents duplicate publishes under multi-instance deployment. See ADR-005.
- ARQ job handler (Layer 4) instantiates the `PublishPostUseCase` with concrete adapters injected — the use case itself has no knowledge of ARQ.
- Every job must be **idempotent** — use `(post_id, scheduled_at)` as idempotency key stored in Redis.
- Dead-letter: after 3 retries, use case moves post to `FAILED` status with full error context stored as a domain event.
- **Token refresh job:** `TokenRefreshJob` runs daily, queries channels with `token_expires_at < now() + 7 days`, enqueues per-channel refresh tasks. TikTok uses a 4-hour refresh window. See ADR-007.
- Worker health: each ARQ worker emits a heartbeat to Redis every 60s (`worker:heartbeat:{id}`, TTL=120s). See ADR-012.

### 7.8 Database Rules

See [ADR-010](docs/adr/010-database-connection-pooling.md) for connection pool configuration.

- Async SQLAlchemy 2.0 with `asyncpg` driver — lives entirely in Layer 4.
- All schema changes via **Alembic** migrations. Every migration must have a working `downgrade()`.
- ORM models (`frameworks/orm_models.py`) are **never** passed across the Layer 3/2 boundary — the repository adapter converts them to domain entities before returning.
- Use UUIDs (v7 for sortability) as primary keys.
- Soft deletes on all user content tables: `deleted_at`, `deletion_scheduled_at` columns required. See ADR-009.
- `created_at` / `updated_at` on every table, auto-managed via SQLAlchemy events.
- Connection pool: `pool_size=DB_POOL_SIZE`, `pool_pre_ping=True`, `pool_recycle=1800`. Formula: `floor(postgres_max_connections / (uvicorn_workers + arq_workers + 2))`.
- All repository `find*` queries must filter `deleted_at IS NULL` by default — enforced at base repository class.

### 7.9 API Design

- RESTful, versioned: `/api/v1/...`
- Pagination: cursor-based for feeds, offset for admin lists.
- Response envelope: `{"data": ..., "meta": {...}}`
- Errors: RFC 9457 ProblemDetail `{"type": ..., "title": ..., "status": ..., "detail": ...}`
- OpenAPI auto-generated at `/api/docs` — gated behind auth in production.

---

## 8. Social Platform Integration Details

See [ADR-006](docs/adr/006-rate-limit-strategy.md) for rate limit implementation, [ADR-007](docs/adr/007-token-refresh-scheduling.md) for token refresh, [ADR-013](docs/adr/013-tiktok-integration-scope.md) for TikTok specifics.

### 8.1 Instagram (Graph API)
- Auth: OAuth 2.0 via Facebook Login (Instagram uses FB infrastructure).
- Required permissions: `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`.
- Content publishing: use Content Publishing API (async for video — poll status).
- Rate limits: **25 calls/hour per token** — tracked via `RateLimitService` (ADR-006), Redis key per `channel.id`.
- Token expiry: 60 days. Proactive refresh at 7-day window (ADR-007).
- Webhook: subscribe to `mentions` and `comments` for engagement data.

### 8.2 Facebook (Graph API v19+)
- Auth: OAuth 2.0. Required permissions: `pages_manage_posts`, `pages_read_engagement`, `publish_to_groups` (optional).
- Publishing to Pages only — not personal profiles (FB policy).
- Long-lived tokens: exchange short-lived for 60-day tokens, store encrypted, auto-refresh (ADR-007).
- Rate limits: 200 calls/hour per user per app — tracked via `RateLimitService`.

### 8.3 TikTok (Content Posting API v2) — See ADR-013
- Auth: OAuth 2.0 with PKCE.
- Required scopes: `video.upload`, `video.publish`.
- **App review required for production access — initiate in Phase 1 (takes 2–4 weeks).**
- Support both Creator and Business account types; store `tiktok_account_type` in `Channel` entity.
- File size limits: fetch dynamically from TikTok API — do NOT hard-code.
- Token expiry: access token 24 hours (4-hour refresh window), refresh token 365 days.
- Publishing is always two-phase async: init → chunked upload → poll status. See ADR-013.
- Post fields required: `tiktok_disclosure_type`, `tiktok_allow_comment`, `tiktok_allow_duet`, `tiktok_allow_stitch`.

### 8.4 X / Twitter (API v2)
- Auth: OAuth 2.0 with PKCE (not OAuth 1.0a).
- Required scopes: `tweet.read`, `tweet.write`, `users.read`, `offline.access`.
- Media upload: use v1.1 media upload endpoint (v2 doesn't support it yet — known inconsistency).
- Thread support: chain tweet IDs via `reply.in_reply_to_tweet_id`.
- Rate limits: **17 tweets/day (free tier), 100/day (basic tier)** — store user's tier in `Channel`, surface free tier limitation prominently in the UI.

### 8.5 OAuth Callback Security (all platforms)
- Always validate `state` parameter against session-stored CSRF token.
- Store tokens encrypted (Fernet, key = `ENCRYPTION_KEY`). Never log tokens.
- Proactive token refresh via scheduled job — see ADR-007.
- On refresh failure: emit `TokenRefreshFailed` event → notify workspace owners → set channel to `NEEDS_RECONNECT`.
- Provide user-facing reconnect flow when refresh fails.
- On account deletion: revoke tokens with each platform's revocation endpoint before deleting records. See ADR-009.

### 8.6 Rate Limit Service (all platforms) — See ADR-006
- `RateLimitService` is a shared Layer 2 port with a Redis sliding-window adapter.
- All channel gateways call `check_and_consume()` before every external API call.
- On 429: parse `Retry-After`, set Redis backoff key, re-queue ARQ job with `defer_by=retry_after + jitter`.
- Emit `platform.rate_limit.low_remaining` metric when < 20% quota remains.

---

## 9. Observability Stack

### 9.1 Components
| Signal | Tool | Export |
|---|---|---|
| Traces | OpenTelemetry SDK → OTLP | Jaeger (dev), hosted OTLP (prod) |
| Metrics | OpenTelemetry SDK → OTLP | Prometheus + Grafana |
| Logs | structlog → JSON | Loki or CloudWatch |

### 9.2 Instrumentation Checklist (per new module)
- [ ] Trace spans around all use case entry points.
- [ ] Trace spans around all external HTTP calls (social platform APIs).
- [ ] DB query spans (auto via SQLAlchemy instrumentation — verify it's active).
- [ ] Custom metrics: counters for domain events, histograms for external API latency.
- [ ] Structured log fields: `workspace_id`, `user_id`, `platform`, `post_id` on every log line inside a request context.
- [ ] Error events attached to spans with exception details.
- [ ] **Scheduler module additionally:** `scheduler:leader_lock` Redis key as health signal; alert if absent > 90s.
- [ ] **Worker process additionally:** heartbeat emitted every 60s (`worker:heartbeat:{id}`, TTL=120s); `queue.depth` gauge polled every 30s. See ADR-012.
- [ ] **Rate limit metrics:** `platform.rate_limit.low_remaining` counter with `{platform, token_id}` labels. See ADR-006.
- [ ] **DB pool metrics:** `db.pool.checked_out`, `db.pool.overflow`, `db.pool.queue_size` emitted every 30s. See ADR-010.

### 9.3 core/telemetry.py Responsibilities
- Initialise TracerProvider, MeterProvider, LoggerProvider once at startup.
- Export via OTLP gRPC to `OTEL_EXPORTER_OTLP_ENDPOINT`.
- Instrument: FastAPI (via `opentelemetry-instrumentation-fastapi`), SQLAlchemy, httpx, Redis/ARQ.
- Expose `get_tracer(name)` and `get_meter(name)` helpers for module use.

---

## 10. Testing Strategy

### 10.1 Coverage Targets
| Layer | Minimum Coverage | Test Type |
|---|---|---|
| **Layer 1** — Entities & value objects | 95% | Unit (pure Python, zero mocks needed) |
| **Layer 2** — Use cases | 90% | Unit (mock all output ports with `AsyncMock`) |
| **Layer 3** — Repository & gateway adapters | 80% | Integration (real test DB / httpx mocking) |
| **Layer 4** — Routers (controllers end-to-end) | 85% | Integration (TestClient + test DB) |
| Critical user flows | Key paths | E2E (Playwright) |

**Test isolation rule:** Unit tests (layers 1 & 2) must never touch a database, network, or filesystem. Any test that does is an integration test and belongs in `tests/integration/`.

### 10.2 Backend Test Conventions
```python
# Unit test: domain / use case
# Use pytest + pytest-asyncio
# Mock all ports with unittest.mock.AsyncMock
# File: tests/unit/test_schedule_post_use_case.py

# Integration test: router + DB
# Use pytest + httpx.AsyncClient + test DB (separate schema)
# Use factory_boy for fixtures
# File: tests/integration/test_posts_api.py

# Never use production DB — always isolated test DB
# Reset DB between test runs via Alembic downgrade/upgrade
```

### 10.3 Frontend Test Conventions
- Unit/component tests: **Vitest + React Testing Library**.
- E2E: **Playwright** — test critical flows (auth, connect channel, schedule post, view calendar).
- Mock API: **MSW (Mock Service Worker)** for component tests.

---

## 11. Code Quality Gates

### Backend
```bash
# Must all pass with zero errors before committing
ruff check .          # linting
ruff format --check . # formatting
mypy .                # type checking (strict mode)
pytest --cov=. --cov-fail-under=85
pip-audit             # security audit
```

### Frontend
```bash
next lint
tsc --noEmit
vitest run --coverage
npm audit --audit-level=high
```

### Pre-commit hooks (`.pre-commit-config.yaml`)
Install: `pre-commit install` after cloning.  
Hooks: ruff, mypy (fast), gitleaks (secret detection), conventional-commits.

---

## 12. Claude Code Agent Guidance

### 12.1 Task Execution Order
When implementing a new feature, always build **inside-out** — innermost layer first, outermost last. This ensures each layer is testable before the next is built.

1. **Layer 1 — Entities:** Define domain entities, value objects, domain exceptions.
2. **Layer 2 — Use case ports:** Define abstract output port interfaces (ABCs) the use case needs.
3. **Layer 2 — Use case:** Implement the use case class against those abstract ports.
4. **Tests (unit):** Write unit tests for the use case with all ports mocked (`AsyncMock`). Tests must pass before proceeding.
5. **Layer 3 — Repository/gateway adapters:** Implement concrete port interfaces using SQLAlchemy / httpx.
6. **Tests (integration):** Write integration tests for adapters against a real test DB or httpx mocks.
7. **Layer 3 — Controller & presenter:** Translate HTTP ↔ use case DTOs.
8. **Layer 4 — ORM models:** Define SQLAlchemy models; write Alembic migration.
9. **Layer 4 — Router & DI:** Wire FastAPI router; inject concrete adapters via `Depends()`.
10. **Frontend:** data-fetching hook → UI component → page integration.
11. **Observability:** Add OpenTelemetry spans/metrics at use case entry points and adapter boundaries.
12. **Docs:** Update `.env.example` and `docs/adr/` if decisions were made.

### 12.2 Before Writing Any Code
- Check if a similar pattern already exists in the codebase — follow it.
- Check `docs/adr/` for relevant architecture decisions.
- If adding a new npm or PyPI package, evaluate it against §6.2 criteria and document the decision.

### 12.3 Database Changes
- **Always** create an Alembic migration. Never use `Base.metadata.create_all()` except in tests.
- Run `alembic revision --autogenerate -m "description"` then review the generated file — autogenerate is a starting point, not gospel.
- Every migration must have a working `downgrade()` function.

### 12.4 When Stuck or Uncertain
- Prefer asking for clarification over making assumptions on security, data model, or OAuth scope decisions.
- Log a note in the relevant `docs/adr/` file when making a non-obvious architectural choice.
- Never silently change the architecture to make a task easier — surface the trade-off first.

### 12.5 File Size Guidelines
- Python files: > 300 lines is a signal to review for split opportunities — not a hard limit.
- React components: ≤ 250 lines. Extract sub-components or hooks if exceeded.
- Test files: no limit, but group by feature.
- **Exempt from line-count scrutiny:** `ports.py`, `exceptions.py`, `orm_models.py` — these grow with the module and splitting them creates unnecessary import complexity. Apply the single-responsibility principle instead: one file = one cohesive set of concerns.

---

## 13. Key Data Models (Conceptual — ORM and domain entities are separate)

```
Workspace          1──* User (via WorkspaceMember)
Workspace          1──* Channel (connected social account)
Workspace          1──* Post

Post               *──* Channel (via PostChannel — one row per target platform)
PostChannel        1──1 PublishResult (after publishing)

Post               1──* MediaAsset
Post               1──* PostVersion (audit trail)

Workspace          stores: default_timezone (IANA string, e.g. "Asia/Colombo")  [ADR-008]
                           deleted_at, deletion_scheduled_at                      [ADR-009]

Channel            stores: platform, external_account_id,
                           encrypted_access_token, encrypted_refresh_token,
                           token_expires_at, scopes[],
                           status (ACTIVE|NEEDS_RECONNECT|DISCONNECTED),
                           tiktok_account_type ("creator"|"business") [ADR-013]
                           deleted_at, deletion_scheduled_at           [ADR-009]

Post               stores: status (DRAFT|SCHEDULED|PUBLISHING|PUBLISHED|FAILED),
                           scheduled_at_utc (always UTC, timezone-aware),  [ADR-008]
                           user_timezone (IANA string),                    [ADR-008]
                           content (per platform via JSONB),
                           created_by (user_id),
                           deleted_at, deletion_scheduled_at               [ADR-009]

PostChannel        stores: platform_post_id (returned by platform after publish),
                           tiktok_disclosure_type, tiktok_allow_comment,   [ADR-013]
                           tiktok_allow_duet, tiktok_allow_stitch

MediaAsset         stores: r2_key, cdn_url, mime_type, file_size_bytes,    [ADR-004]
                           width_px, height_px, duration_seconds,
                           status (PENDING|READY|FAILED),
                           deleted_at, deletion_scheduled_at               [ADR-009]
```

**Soft delete rule:** Every table with user content has `deleted_at` and `deletion_scheduled_at`. All repository queries filter `deleted_at IS NULL` by default. See ADR-009.

---

## 14. Phased Roadmap (for context, not blocking current work)

| Phase | Scope |
|---|---|
| **1 — Foundation** | Auth (JWT, ADR-003), Workspace + `DeleteWorkspaceUseCase` (ADR-009), Channel connect (all 4 platforms), Post CRUD + scheduling (UTC+timezone, ADR-008), Media upload to R2 (ADR-004), Token refresh scheduler (ADR-007), Scheduler distributed lock (ADR-005), CI/CD pipeline + staging (ADR-002), TikTok app review submission (ADR-013), **Conversational Composer + AG-UI/A2UI layer** (ADR-015, §16), Calendar view, design system tokens (§17) |
| **2 — Publishing** | ARQ worker pool, publish to all 4 platforms, rate limit service (ADR-006), retry/dead-letter, status webhooks, worker health monitoring (ADR-012), load testing (ADR-014) |
| **3 — Analytics** | Engagement metrics pull, dashboard, per-post analytics, GDPR data export (ADR-009) |
| **4 — Collaboration** | Team roles (Owner/Editor/Viewer), approval workflows, comments on drafts |
| **5 — AI Features** | Caption generation, best-time suggestions, hashtag recommendations |
| **6 — Scale** | Multi-workspace billing, white-label, API for third-party integrations, PgBouncer (ADR-010), Redis Sentinel (ADR-011) |

> **Phase 1 is larger than originally planned** — the ADR review moved GDPR deletion scaffolding, token refresh scheduling, the distributed scheduler lock, and CI/CD pipeline from deferred work into Phase 1. These are correctness and security requirements that cannot be retrofitted.

---

## 15. Useful Commands Reference

```bash
# Backend
uv add <package>                          # add dependency
alembic revision --autogenerate -m "msg"  # generate migration
alembic upgrade head                      # apply migrations
arq backend.core.worker.WorkerSettings   # run job worker
k6 run infra/load-tests/scheduling-burst.js  # run load test scenario
pytest tests/unit -x -v                  # run unit tests, stop on first fail

# Frontend
npm run dev                              # dev server
npm run build && npm run start           # production build test
npx shadcn@latest add <component>        # add shadcn component
npm run test:unit                        # Vitest component tests
npm run test:e2e                         # Playwright E2E tests
npm run test:e2e -- --grep compose       # Compose flow tests only (§16.9)

# Docker
docker compose up -d                     # start all services
docker compose logs -f backend           # tail logs
docker compose exec postgres psql -U app # DB shell

# Code quality
pre-commit run --all-files               # run all hooks
mypy backend/ --strict                   # type check
ruff check backend/ --fix                # lint + autofix
```

---


## 16. Conversational UI and AG-UI / A2UI Protocol

See [ADR-015](docs/adr/015-conversational-ui-agui.md) for the architectural decision.

### 16.1 Architecture Overview

Post creation is **chat-first**. The user types natural language; the `ComposeAgent` (Claude-powered FastAPI endpoint) responds by streaming text and embedding rich interactive component cards inline in the conversation. There is no separate form-based compose page.

```
User message → POST /api/v1/compose/stream (JWT Bearer, SSE response)
             → ComposeAgent (FastAPI + Anthropic SDK, tool use)
             → SSE stream of AG-UI events
             → @ag-ui/client (frontend) parses + dispatches events
             → Text events     → ChatMessage bubble streamed in
             → TOOL_CALL event → A2uiRegistry looks up component type
                               → AG-UI card mounted inline below AI bubble
             → STATE_DELTA     → fast-json-patch applied to card props
             → User action     → card emits event → POST back to agent
             → "Schedule" confirmed → SchedulePostUseCase called
             → queryClient.invalidateQueries(['calendar', 'queue'])
             → Post appears in CalendarView
```

### 16.2 AG-UI Event Types

| Event | Direction | Frontend action |
|---|---|---|
| `RUN_STARTED` | Agent → client | Show typing indicator in chat |
| `TEXT_MESSAGE_CONTENT` | Agent → client | Stream text into current `ChatMessage` bubble |
| `TOOL_CALL_START` | Agent → client | Look up `type` in `A2uiRegistry`, mount component |
| `TOOL_CALL_END` | Agent → client | Component fully hydrated — no-op |
| `STATE_SNAPSHOT` | Agent → client | Replace component props entirely |
| `STATE_DELTA` | Agent → client | Apply JSON Patch (RFC 6902) to component props |
| `RUN_FINISHED` | Agent → client | Enable action buttons, hide typing indicator |
| `RUN_ERROR` | Agent → client | Show error bubble, re-enable input |
| `component_event` | Client → agent | User interaction on an AG-UI card (e.g. platform selected) |

### 16.3 A2UI Component Catalog (allowlist — no additions without ADR update)

All components live in `components/agui/cards/`. The `A2uiRegistry.tsx` is the hard allowlist.

| A2UI `type` | React component | Purpose |
|---|---|---|
| `PlatformPicker` | `PlatformPicker.tsx` | Multi-select channel chips; emits `platform_selected` |
| `PostComposer` | `PostComposer.tsx` | Tiptap editor, per-platform char counters, media dropzone, datetime picker |
| `TimeSlotSuggestion` | `TimeSlotSuggestion.tsx` | AI best-time slots with engagement score bars |
| `PostPreview` | `PostPreview.tsx` | Platform-accurate preview — IG card / Twitter card / TikTok cover |
| `MediaPicker` | `MediaPicker.tsx` | R2 asset browser + react-dropzone; validates type/size per platform |
| `ScheduleConfirmation` | `ScheduleConfirmation.tsx` | Post-schedule summary with edit/reschedule/cancel |

**Security rule:** `A2uiRegistry.tsx` must never have a `default` or catch-all case. Unknown `type` → log warning → return null. No exceptions.

### 16.4 A2UI JSON Payload (what the backend emits per TOOL_CALL)

```typescript
// types/a2ui.ts
interface A2UiPayload {
  a2ui_version: "0.8";
  components: Array<{
    id: string;                          // stable ID used for STATE_DELTA targeting
    type: string;                        // must match A2uiRegistry key
    props: Record<string, unknown>;      // validated per-component by Zod schema
  }>;
}
// $ref binding: "platforms": "$ref:platform-picker-01.selected"
// AgUiRenderer resolves $ref bindings reactively when referenced component state changes.
```

### 16.5 Compose Session State (`compose-store.ts`)

```typescript
interface ComposeStore {
  sessionId: string | null;
  messages: ChatMessage[];
  mountedComponents: Map<string, A2UiPayload["components"][0]>;
  componentStates: Map<string, Record<string, unknown>>;
  isStreaming: boolean;
  error: string | null;
  // actions
  startSession(): void;
  appendMessage(msg: ChatMessage): void;
  mountComponent(component: A2UiPayload["components"][0]): void;
  applyStateDelta(id: string, patch: Operation[]): void;    // fast-json-patch Operation
  setError(msg: string): void;
  reset(): void;
}
```

### 16.6 Backend ComposeAgent (Clean Architecture placement)

```
modules/compose/
├── entities/
│   ├── compose_session.py        # ComposeSession, ChatMessage, SessionStatus
│   └── exceptions.py
├── use_cases/
│   ├── ports.py                  # LLMPort(ABC), ComposeSessionRepositoryPort(ABC)
│   └── run_compose_turn.py       # RunComposeTurnUseCase — calls LLM, emits AG-UI events
├── interface_adapters/
│   ├── anthropic_llm.py          # LLMPort implementation (Anthropic SDK + tool use)
│   ├── agui_emitter.py           # Builds AG-UI SSE event dicts from LLM output
│   ├── session_repository.py     # Persists session messages to Redis (TTL=24h)
│   └── controllers.py
└── frameworks/
    ├── router.py                 # GET /api/v1/compose/stream (SSE, JWT required)
    └── dependencies.py
```

**Agent tools** (what the LLM can call to render components):
- `render_platform_picker(available, selected)` → `PlatformPicker`
- `render_post_composer(platforms, draft, suggested_time, char_limits)` → `PostComposer`
- `suggest_time_slots(platform, workspace_id)` → queries analytics, returns `TimeSlotSuggestion`
- `preview_post(platform, content, media_asset_ids)` → `PostPreview`
- `schedule_post(post_data)` → calls `SchedulePostUseCase`, returns `ScheduleConfirmation`

### 16.7 SSE Endpoint Contract

```
GET /api/v1/compose/stream
Authorization: Bearer <access_token>
Content-Type: application/json (request body)
Accept: text/event-stream

Body: { "message": string, "session_id": string | null, "session_state": object }
Response: text/event-stream
Each event: data: {"type": "<AG-UI type>", "payload": {...}}


```

Frontend reconnects on disconnect with exponential backoff (100ms, 200ms, 400ms). After 3 failures, show `RUN_ERROR` state and re-enable input.

### 16.8 Playwright E2E Tests (§10.3) — Compose Flow

File: `frontend/tests/e2e/compose-flow.spec.ts`. Must cover:
- [ ] User types message → agent text streams in
- [ ] `PlatformPicker` card appears → user selects platforms → card updates reactively
- [ ] `PostComposer` appears → content editable → char counter updates per platform
- [ ] Media attach → file validates → thumbnail appears in composer
- [ ] Time slot selected → composer datetime field updates
- [ ] "Schedule all" clicked → `ScheduleConfirmation` card appears
- [ ] Calendar navigated to → scheduled post pill visible on correct date
- [ ] SSE disconnect simulation → reconnect attempt → error state after max retries

---

## 17. Design System

`tailwind.config.ts` is the canonical source. Reference tokens via Tailwind classes or CSS custom properties — never hardcode hex values.

### 17.1 Colour Tokens

```typescript
// tailwind.config.ts extend.colors
{
  brand: {
    50:  '#EEEDFE',   // hover backgrounds, chip fills
    100: '#CECBF6',
    200: '#AFA9EC',   // subtle borders
    400: '#7F77DD',   // PRIMARY — buttons, links, active states, focus rings
    600: '#534AB7',   // pressed state
    800: '#3C3489',   // text on brand tint backgrounds
    900: '#26215C',
  },
  platform: {
    instagram: '#E4405F',
    facebook:  '#1877F2',
    tiktok:    '#010101',
    twitter:   '#1DA1F2',
  }
  // success / warning / danger / info → use shadcn/ui CSS vars, not hardcoded values
}
```

**Colour rules:**
- `brand-400` is the only primary action colour. All primary buttons, links, active nav items, focus rings.
- `platform.*` colours used **only** for platform indicator dots and badge backgrounds — nowhere else.
- Never use Tailwind `purple-*`, `indigo-*`, `violet-*` — use `brand-*`.
- Light/dark mode handled by shadcn/ui CSS variables for all semantic colours.

### 17.2 Typography

```
Font: Inter (sans), JetBrains Mono (mono — code and char counters only)

Scale used in components:
  text-xs   (12px) — metadata, timestamps, char counters, platform labels
  text-sm   (14px) — body, list items, inputs, button labels  ← most common
  text-base (16px) — page body (rarely used in app chrome)
  text-lg   (18px) — section headings
  text-xl   (20px) — page titles

Weights: font-normal (400) body · font-medium (500) labels and headings
Never use: font-semibold (600) or font-bold (700) — too heavy against the UI
```

### 17.3 Spacing

Standard 4px-base Tailwind scale. Preferred values:

| Context | Class | px |
|---|---|---|
| Icon gap / badge padding | `gap-1 px-2` | 4–8 |
| Component internal padding | `p-3` or `px-3 py-2` | 8–12 |
| Card padding | `p-4` | 16 |
| Section / card gap | `gap-4` | 16 |
| Page section gap | `gap-6` or `gap-8` | 24–32 |

### 17.4 Border Radius

```
rounded-md    (6px)  — buttons, inputs, badges, chips
rounded-lg    (8px)  — cards, dropdowns, modals
rounded-xl    (12px) — large surface cards (PostPreview, compose shell)
rounded-full         — platform dot indicators and avatar circles ONLY
```

### 17.5 Shadows

No decorative shadows. Two exceptions:
- `ring-2 ring-brand-400 ring-offset-1` — keyboard focus ring on all interactive elements
- `shadow-sm` — modals and dropdown menus (to lift off page background)

### 17.6 Platform Indicator Convention

Always use `PlatformIcon.tsx` for platform identification. Never raw emoji or text abbreviations.

```tsx
// ✅
<PlatformIcon platform="instagram" className="w-4 h-4 text-platform-instagram" />

// ❌
<span>📸</span>   <span>IG</span>   <span style={{color:'#E4405F'}}>...</span>
```

### 17.7 Post Status Badge Colours

Defined in `PostStatusBadge.tsx`. Never inline these elsewhere.

| Status | Tailwind classes |
|---|---|
| `DRAFT` | `bg-gray-100 text-gray-600 border-gray-300` |
| `SCHEDULED` | `bg-brand-50 text-brand-800 border-brand-200` |
| `PUBLISHING` | `bg-amber-50 text-amber-700 border-amber-200` |
| `PUBLISHED` | `bg-green-50 text-green-700 border-green-200` |
| `FAILED` | `bg-red-50 text-red-700 border-red-200` |
| `NEEDS_RECONNECT` | `bg-amber-50 text-amber-700 border-amber-300` |

### 17.8 Chat Bubble Styles

```
AI bubble:    bg-gray-100 text-gray-900 rounded-lg rounded-tl-sm max-w-sm
User bubble:  bg-brand-400 text-white rounded-lg rounded-tr-sm max-w-sm
AG-UI card:   bg-white border border-gray-200 rounded-lg p-4 mt-2 max-w-sm
              (floats below AI bubble, full-width of bubble column)
```

### 17.9 Calendar Post Pill Colours

```
Instagram:   bg-pink-50 text-pink-800 border border-pink-200
Facebook:    bg-blue-50 text-blue-800 border border-blue-200
TikTok:      bg-gray-100 text-gray-700 border border-gray-300
X / Twitter: bg-sky-50 text-sky-800 border border-sky-200
Multi:       bg-brand-50 text-brand-800 border border-brand-200  (+ broadcast icon)
```

All pill colours defined in `CalendarPostPill.tsx` — indexed by `platform` prop.

---

## 18. Page Inventory and Route Map

Update this table when adding any new route.

| Route | File | Auth | Description |
|---|---|---|---|
| `/login` | `(auth)/login/page.tsx` | Public | Email/password login |
| `/signup` | `(auth)/signup/page.tsx` | Public | Registration |
| `/auth/callback/[platform]` | `(auth)/callback/[platform]/page.tsx` | Public | OAuth redirect handler — all 4 platforms |
| `/compose` | `(app)/compose/page.tsx` | Required | **Default landing page.** Conversational post creator |
| `/calendar` | `(app)/calendar/page.tsx` | Required | Month/week/day scheduling calendar |
| `/queue` | `(app)/queue/page.tsx` | Required | Ordered upcoming post queue |
| `/analytics` | `(app)/analytics/page.tsx` | Required | Engagement metrics dashboard |
| `/channels` | `(app)/channels/page.tsx` | Required | Connected accounts + connect new |
| `/channels/[platform]/connect` | `(app)/channels/[platform]/connect/page.tsx` | Required | OAuth initiation per platform |
| `/settings` | `(app)/settings/page.tsx` | Required | Workspace settings, timezone, members |
| `/settings/account` | `(app)/settings/account/page.tsx` | Required | User profile, password, delete account |

### 18.1 Default Navigation

```
Login → /compose   (chat interface is the primary creation surface)

Sidebar order: Compose · Calendar · Queue · Analytics · Channels · Settings
```

### 18.2 Empty States (use `EmptyState.tsx` — never a blank area)

| Page | Message | CTA |
|---|---|---|
| `/compose` | "What would you like to post today?" | Suggestion chips (auto-trigger compose) |
| `/calendar` | "No posts scheduled yet" | "Start composing" → `/compose` |
| `/queue` | "Your queue is empty" | "Schedule a post" → `/compose` |
| `/analytics` | "No published posts yet — analytics appear once posts go live" | "Go to compose" → `/compose` |
| `/channels` | "No channels connected" | "Connect Instagram" (first) |

### 18.3 Loading States (use `Skeleton` — never a blank white area)

Every page must show skeleton content while data loads:

| Page | Skeleton pattern |
|---|---|
| `/compose` | 2–3 skeleton chat bubbles |
| `/calendar` | Skeleton grid cells with 2–3 post pill skeletons |
| `/queue` | 4–5 skeleton `QueueItem` rows |
| `/analytics` | 4 skeleton `MetricsCard` + skeleton chart |
| `/channels` | 2–3 skeleton `ChannelCard` rows |

---
*Last updated: ADR-015 added. §§16–18 added covering conversational UI, AG-UI/A2UI protocol, design system, and page inventory. §§2, 6, 14, 15 updated. See `docs/adr/` for full decision log.*
