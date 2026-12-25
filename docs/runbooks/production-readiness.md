# Production readiness checklist

Things that must be true before Postweave serves real users. Work through it
before the first production deploy and re-check it after changes to auth,
deployment or configuration. Each item says how to confirm it.

Related: [local development](local-development.md) ·
[Post for Me rollout](postforme-rollout.md) ·
[ADR-017: refresh token cookie](../adr/017-refresh-token-httponly-cookie.md)

---

## 1. Sessions and auth cookies (ADR-017)

The refresh token is an `HttpOnly; SameSite=Strict` cookie set by the API.
The browser only sends it if the app and API are on the **same site**.

| # | Step | Confirm by |
|---|---|---|
| 1.1 | Put the app and API on the same registrable domain, e.g. `app.postweave.com` + `api.postweave.com`. Different domains (`postweave.app` + `postweave-api.com`) will **not** work as-is. Serving the API through the frontend's origin is possible but is a code change, not a config switch: the existing `/api/backend` rewrite in `next.config.mjs` exposes auth at `/api/backend/v1/auth/*`, while the cookie is scoped to `Path=/api/v1/auth` (so the browser wouldn't send it) and the clients (`lib/api.ts`, `lib/auth-tokens.ts`, `use-compose-stream.ts`) call `/api/v1` directly. Both the client base URL and the cookie path would have to change together. | After logging in, reload the page: you stay signed in |
| 1.2 | Set `ENVIRONMENT=production`. This makes the cookie `Secure` (HTTPS only) and hides `/api/docs`. Do not set `AUTH_COOKIE_SECURE=false` in production. | Response to `POST /api/v1/auth/login` has `Set-Cookie: postweave_refresh=…; Secure; HttpOnly; SameSite=strict` |
| 1.3 | Leave `AUTH_COOKIE_DOMAIN` unset unless the API must set the cookie for a parent domain. Host-only is the safer default. | `Set-Cookie` has no `Domain=` attribute |
| 1.4 | Set `CORS_ALLOWED_ORIGINS` to the exact production app origin(s), e.g. `https://app.postweave.com`. No `localhost`, no `*` (the API refuses `*` in production). | Browser console has no CORS errors on login |
| 1.5 | Set `NEXT_PUBLIC_API_URL` to the production API origin **at frontend build time**. It is baked into the client bundle. | Network tab: API calls go to the production API host |
| 1.6 | Deploy the backend and frontend of the cookie change **together**. The old frontend reads `refresh_token` from response bodies, which the new API no longer sends. | Login, reload and logout all work right after the deploy |
| 1.7 | Expect every existing user to be signed out once by the cookie release. Their old refresh tokens lived in `localStorage`; the new frontend deletes them and only trusts the cookie. Tell users if that matters. | — |
| 1.8 | Add a `Content-Security-Policy` header to the frontend (ADR-017 action item). It limits where an injected script could load from or send data. | `curl -I https://app…` shows the header; app still works |

## 2. Secrets and configuration

| # | Step | Confirm by |
|---|---|---|
| 2.1 | Set a strong, unique `SECRET_KEY`. The default (`dev-only-secret-do-not-use-in-prod`) must never reach production. | Value differs from the default |
| 2.2 | Generate RS256 keys and set `JWT_PRIVATE_KEY` / `JWT_PUBLIC_KEY`. Without them, login fails with "JWT key not configured". | Login returns 200 |
| 2.3 | Set `ENCRYPTION_KEY` to a valid Fernet key (32 bytes, url-safe base64): `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. The settings don't validate it at startup; a bad key only shows up as 500s on `/channels`. **Never rotate it casually**: it encrypts stored channel tokens. | `GET /api/v1/channels` returns 200 |
| 2.4 | Keep production secrets out of the repo and images (the `.dockerignore` files exclude `.env*`). Use the host's secret manager. | `docker run --rm <image> ls -a` shows no `.env` |

## 3. Images and runtime

| # | Step | Confirm by |
|---|---|---|
| 3.1 | **Frontend image runs the dev server.** `frontend/Dockerfile` ends with `CMD ["npm", "run", "dev"]`. Production needs `npm run build` at image build time and `npm run start` (or a standalone output) at runtime. | Container logs show `next start`, not `next dev` |
| 3.2 | Backend: run uvicorn **without** `--reload` (only `docker-compose.yml` adds it; the Dockerfile `CMD` is correct). Run the ARQ worker as its own process. | Process list: no `--reload`; worker logs show it started |
| 3.3 | Build images from a clean checkout so `.dockerignore` applies. Host `node_modules` in an image breaks Turbopack (see `fix/dockerignore`). | `node_modules/@next` in the image has only `swc-linux-*` |
| 3.4 | Run `alembic upgrade head` as a deploy step before the new API version takes traffic. | `alembic current` shows `(head)` |

## 4. Integrations

| # | Step | Confirm by |
|---|---|---|
| 4.1 | Complete the Post for Me production steps in [postforme-rollout.md](postforme-rollout.md) (redirect URL on the production domain, webhook secret, public HTTPS media URL). | That runbook's checks pass |

---

**Maintaining this list:** when a change adds a production prerequisite, add
it here in the same PR.
