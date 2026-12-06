# Postweave

A production-grade social media posting and scheduling platform.
Compose with a chat-first AI assistant, schedule across Instagram, Facebook, TikTok, and X/Twitter, and ship on your timezone.

> **Architecture and engineering rules:** see [CLAUDE.md](CLAUDE.md). It is the authoritative spec — read it before contributing.
> **Decision log:** see [docs/adr/](docs/adr/README.md).

---

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 14 · TypeScript · Tailwind · shadcn/ui · TanStack Query · Zustand · Tiptap · AG-UI |
| Backend | FastAPI · Python 3.12 · async SQLAlchemy 2 · Alembic · Pydantic v2 |
| Runtime | PostgreSQL 16 · Redis 7 · ARQ workers · APScheduler |
| Observability | OpenTelemetry (traces, metrics, logs) · structlog · OTLP collector |
| Media | Cloudflare R2 (S3-compatible) |
| AI | Anthropic Claude (compose agent, tool use, prompt caching) |
| CI/CD | GitHub Actions · staged deploy (develop → staging, main → production) |

---

## Repository Layout

```
postweave/
├── backend/         FastAPI app — Clean Architecture (entities → use cases → adapters → frameworks)
├── frontend/        Next.js 14 app — App Router, design tokens, AG-UI composer
├── infra/           OTel collector config, future IaC
├── docs/adr/        15 architecture decision records
└── .github/         CI/CD workflows
```

Per-module structure (backend) follows CLAUDE.md §7.5:

```
modules/<name>/
├── entities/             # Pure Python, no framework imports
├── use_cases/            # Application rules + abstract ports
├── interface_adapters/   # SQLAlchemy repos, httpx gateways, controllers, presenters
└── frameworks/           # FastAPI router, DI, ARQ worker, ORM models
```

---

## Quick Start (Local Dev)

```bash
# 1. Configure
cp .env.example .env
# Fill in: ENCRYPTION_KEY, JWT_PRIVATE_KEY / JWT_PUBLIC_KEY (base64 RS256 PEM),
# and any OAuth / Anthropic / R2 credentials you have.

# Generate Fernet encryption key:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# Generate RS256 keypair (then base64-encode each):
openssl genrsa -out private.pem 2048
openssl rsa -in private.pem -pubout -out public.pem
base64 -i private.pem | tr -d '\n'   # → JWT_PRIVATE_KEY
base64 -i public.pem  | tr -d '\n'   # → JWT_PUBLIC_KEY

# 2. Start infrastructure
docker compose up -d postgres redis otel-collector

# 3. Backend (Poetry manages dependencies)
cd backend
pip install "poetry==1.8.3"   # once, if not already installed
poetry install                 # installs all deps + creates poetry.lock
poetry run alembic upgrade head
poetry run uvicorn main:app --reload --port 8000

# 4. Worker (separate terminal)
cd backend
poetry run arq core.worker.WorkerSettings

# 5. Frontend
cd frontend
npm install
npm run dev    # http://localhost:3000
```

Or run everything via Docker Compose (generate `poetry.lock` first):

```bash
cd backend && poetry install && cd ..
docker compose up
```

---

## Phase 1 — Foundation Scope (this build)

What's wired end-to-end:

- ✅ Auth: signup, login, refresh tokens, JWT RS256
- ✅ Workspaces with soft-delete + GDPR 30-day purge job
- ✅ Posts: draft, schedule, calendar, queue
- ✅ Media: R2 pre-signed upload + asset registry
- ✅ Scheduler: APScheduler polling + Redis leader lock + ARQ workers
- ✅ Channels: full **X/Twitter** OAuth + publish; Instagram/Facebook/TikTok port stubs
- ✅ Compose: SSE chat endpoint + Anthropic Claude tool use + 6 AG-UI/A2UI cards
- ✅ Frontend: conversational composer, calendar, queue, channels, settings
- ✅ Design tokens system, empty + loading states everywhere
- ✅ OpenTelemetry traces/metrics/logs, OTLP export
- ✅ CI/CD GitHub Actions pipeline (lint → security → unit → integration → build → deploy)
- ✅ Initial Alembic migration covering all 11 tables

Out of scope until Phase 2+:

- Real Instagram / Facebook / TikTok integration (foundation has port stubs that fail loudly)
- Engagement analytics pull and dashboards
- Team roles + approval workflows
- Caption generation / best-time suggestions (Phase 5)
- PgBouncer / Redis Sentinel (Phase 6)

---

## Engineering Rules (Summary — see CLAUDE.md for full detail)

1. **Clean Architecture dependency rule** — inner layers never know about outer layers. ORM models are NEVER passed across the Layer 3/2 boundary.
2. **All secrets via `core.config.settings`** — never hard-code, never `os.environ` directly.
3. **OAuth tokens encrypted at rest** with Fernet (`core.security.get_token_encryption()`).
4. **All datetimes UTC-aware** — `datetime.now(UTC)`. Schedule fields store UTC + a separate IANA `user_timezone`.
5. **Soft delete only** for user content. Hard purge runs via daily GDPR worker.
6. **Rate limits per platform** via shared `RedisRateLimiter` before every external API call.
7. **Errors as RFC 9457 ProblemDetail** — global handlers map `DomainError` subclasses to responses.
8. **Design tokens only on the frontend** — `brand-*`, never `purple-*`/`indigo-*`/`violet-*`.
9. **A2UI registry is a hard allowlist** — unknown component types log a warning and return `null`. No catch-all.
10. **Every page must have an empty state AND a loading skeleton** — never a blank surface.

---

## Code Quality Gates

```bash
# Backend
cd backend
poetry run ruff check . && poetry run ruff format --check .
poetry run mypy .
poetry run pytest --cov=. --cov-fail-under=85
poetry run pip-audit

# Frontend
cd frontend
npm run lint
npm run typecheck
npm run test:unit
npm audit --audit-level=high
```

---

## License

Proprietary — all rights reserved.
