# Local Development Runbook

## Prerequisites

- Docker + Docker Compose
- Python 3.12 (or use the backend container)
- [Poetry 1.8+](https://python-poetry.org/docs/#installation) — `pip install "poetry==1.8.3"`
- Node 20+ (or use the frontend container)
- `openssl` for generating keys

## First-time setup

```bash
# Clone and enter
git clone <repo> postweave && cd postweave

# Copy environment template
cp .env.example .env

# Generate Fernet encryption key
python -c "from cryptography.fernet import Fernet; print('ENCRYPTION_KEY=' + Fernet.generate_key().decode())" >> .env

# Generate RS256 keypair for JWT
openssl genrsa -out private.pem 2048
openssl rsa -in private.pem -pubout -out public.pem
echo "JWT_PRIVATE_KEY=$(base64 -i private.pem | tr -d '\n')" >> .env
echo "JWT_PUBLIC_KEY=$(base64 -i public.pem | tr -d '\n')" >> .env
rm private.pem public.pem   # keys are now in .env; clean up

# Set a SECRET_KEY
echo "SECRET_KEY=$(openssl rand -hex 32)" >> .env
```

## Start the stack

### Option A — full Docker

```bash
# Generate poetry.lock first if it doesn't exist
cd backend && poetry install && cd ..

docker compose up
```

Hits `http://localhost:3000` (frontend) and `http://localhost:8000` (API).

### Option B — local Python, dockerized infra

```bash
docker compose up -d postgres redis otel-collector

cd backend
poetry install          # creates .venv and installs all deps (including dev)
poetry run alembic upgrade head
poetry run uvicorn main:app --reload --port 8000 &
poetry run arq core.worker.WorkerSettings &

cd ../frontend
npm install
npm run dev
```

## Reset the database

```bash
docker compose exec postgres psql -U postweave -d postweave -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
cd backend && poetry run alembic upgrade head
```

## Inspect a running session

```bash
# Tail backend logs
docker compose logs -f backend

# Tail worker logs
docker compose logs -f worker

# Psql shell
docker compose exec postgres psql -U postweave

# Redis CLI
docker compose exec redis redis-cli

# Inspect scheduler leader lock
docker compose exec redis redis-cli GET scheduler:leader_lock

# Inspect compose session
docker compose exec redis redis-cli KEYS 'compose:session:*'
```

## Common issues

| Symptom | Fix |
|---|---|
| `poetry install` fails — no `poetry.lock` | Run `poetry lock` first, then `poetry install` |
| Docker build fails — `poetry.lock` not found | Run `poetry install` in `backend/` locally to generate the lock file, then rebuild |
| Backend startup fails on `ENCRYPTION_KEY` | Generate one with `Fernet.generate_key()` |
| Migration fails: enum already exists | Drop the DB schema and re-run `poetry run alembic upgrade head` |
| OAuth callback redirects to `localhost:3000/auth/callback/...` and 404s | Frontend dev server isn't running |
| Compose stream hangs immediately | `ANTHROPIC_API_KEY` is blank or invalid |
| Twitter publish returns NotImplementedError | The channel was connected via a stub gateway — check ADR-013 |

## Running tests

```bash
# Backend unit
cd backend && poetry run pytest tests/unit -ra

# Backend integration (needs postgres + redis up)
poetry run pytest tests/integration -ra

# Backend with coverage
poetry run pytest --cov=. --cov-fail-under=85

# Frontend unit
cd frontend && npm run test:unit

# Frontend E2E (needs the full stack running)
npm run test:e2e
```

## Adding dependencies

```bash
# Add a runtime dependency
cd backend && poetry add <package>

# Add a dev-only dependency
cd backend && poetry add --group dev <package>

# Update all dependencies within constraints
cd backend && poetry update
```
