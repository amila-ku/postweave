# ADR-017: Refresh Token in an HttpOnly Cookie, Access Token in Memory

**Status:** Accepted
**Date:** 2026-12-22
**Deciders:** Engineering Lead
**Refines:** [ADR-003](003-authentication-strategy.md) (JWT access + rotating refresh tokens)

---

## Context

ADR-003 issues a 15-minute JWT access token and a 7-day rotating refresh token.
Until now the API returned both in JSON bodies and the frontend kept both in
`localStorage`. Any script running on the page can read `localStorage`, so an
XSS bug, a compromised npm dependency or a malicious browser extension could
copy the refresh token and keep a user's session alive from another machine
for days. CLAUDE.md §3.2 already preferred httpOnly cookies; HANDOFF listed
this as known debt.

Options considered:

1. **Keep localStorage, add a CSP.** Reduces where a stolen token can be sent,
   but the token is still readable. Rejected as the main fix (a CSP remains a
   worthwhile extra layer).
2. **NextAuth / BFF session.** Tokens live on the Next.js server behind a
   session cookie. Adds a server-side session layer and requires proxying the
   compose SSE stream. More moving parts than the problem needs.
3. **Refresh token in an HttpOnly cookie set by the API; access token in
   memory.** Small change on both sides, keeps the existing auth API.

## Decision

Option 3.

### Refresh token
- Set by `POST /auth/login`, `/auth/signup` and `/auth/refresh` as cookie
  `postweave_refresh` (setting `AUTH_COOKIE_NAME`):
  `HttpOnly; SameSite=Strict; Path=/api/v1/auth; Max-Age=<refresh lifetime>`,
  plus `Secure` everywhere except `ENVIRONMENT=local` (override with
  `AUTH_COOKIE_SECURE`). Host-only unless `AUTH_COOKIE_DOMAIN` is set.
- Never appears in a request or response body. `/auth/refresh` and
  `/auth/logout` read it from the cookie; a body `refresh_token` is ignored.
- `/auth/logout` needs only the cookie (no access token), revokes its token
  and clears the cookie. Idempotent, always 204.

### Access token
- Returned in the JSON body as before, held only in a module variable in
  `frontend/src/lib/auth-tokens.ts`. Never persisted.
- After a reload the frontend calls `/auth/refresh` before its first API
  request. On a 401 it refreshes once and retries.

### CSRF
The CSRF surface is every endpoint that reads or sets the cookie: `/auth/signup`,
`/auth/login`, `/auth/refresh` and `/auth/logout`. All other endpoints use the
Bearer header, which browsers never attach automatically.
1. `SameSite=Strict`: browsers don't send the cookie on cross-site requests, and
   won't store one set by a cross-site response.
2. All four require `Content-Type: application/json` (415 otherwise).
   Cross-origin JSON requests need a CORS preflight, which the origin
   allowlist refuses. This also stops a hostile *same-site* origin (e.g. another
   subdomain) from posting a body with no Content-Type, which FastAPI would
   parse as JSON, to log the victim into the attacker's account (login CSRF).

### Concurrency
Refresh tokens rotate, so two requests presenting the same cookie would revoke
each other. The frontend runs one refresh at a time per tab, and serialises
refreshes across tabs (which share the cookie) with the Web Locks API.

## Consequences

**Positive**
- Page JavaScript can't read the refresh token, so XSS can no longer steal a
  long-lived credential. It can still act within the open tab while it runs.
- Logout works with an expired access token and reliably revokes the session.
  The frontend clears local state only after the server confirms (otherwise
  the surviving cookie would silently sign the user back in) and broadcasts
  the logout to other tabs, whose in-memory tokens would otherwise stay usable
  for up to 15 minutes.

**Negative / trade-offs**
- **The app and API must be same-site** for the browser to send the cookie
  (`SameSite=Strict`). `localhost:3000` / `localhost:8000` qualify, as do
  `app.example.com` / `api.example.com`. Different registrable domains would
  need the API served through the frontend's origin, or a `SameSite=None`
  cookie with stronger CSRF tokens. Proxying is a code change: the existing
  `/api/backend` rewrite serves auth at `/api/backend/v1/auth/*`, outside the
  cookie's `Path=/api/v1/auth`, and the clients call `/api/v1` directly, so the
  client base URL and cookie path must change together.
- Each page load costs one `/auth/refresh` round trip.
- Non-browser clients (scripts, future mobile app) must keep a cookie jar, or
  get a separate token-based flow later.
- Breaking API change for any client reading `refresh_token` from bodies.
  The only client is this frontend, which ships in the same change.

## Action Items
- [x] Cookie set/read/clear in the auth router; JSON-only guard on refresh/logout.
- [x] Frontend: in-memory access token, `credentials: 'include'`, cross-tab lock,
      purge of legacy localStorage tokens.
- [ ] Add a Content-Security-Policy header (defence in depth).
- [ ] Before production: work through section 1 of
      [production-readiness.md](../runbooks/production-readiness.md).
