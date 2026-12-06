# ADR-003: API Authentication Strategy

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Critical — undefined in original plan

---

## Context

The original plan specified NextAuth.js v5 on the frontend and a `SECRET_KEY` env var, but never specified how the FastAPI backend authenticates incoming API requests. This decision affects every single API endpoint, the ARQ worker, and any future third-party API integrations. It cannot be deferred.

Two realistic options were evaluated:

**Option A — Stateless JWT (JSON Web Tokens)**
- Server issues a signed JWT on login; client sends it as a Bearer token.
- Backend validates signature locally — no DB lookup per request.
- Access token: short-lived (15 min). Refresh token: long-lived (7 days), stored in Redis for revocation.
- Pros: scales horizontally without shared session state, simple to implement.
- Cons: access tokens cannot be individually revoked before expiry; refresh token revocation requires Redis lookup anyway.

**Option B — Server-side sessions backed by Redis**
- Server stores session data in Redis on login; issues an opaque session ID in an HttpOnly cookie.
- Every request looks up the session ID in Redis.
- Pros: instant revocation (delete the Redis key), no token expiry edge cases.
- Cons: every request hits Redis; horizontal scaling requires Redis Cluster or sticky sessions consideration; cookie-based auth requires careful CSRF handling.

## Decision

**Option A — Stateless JWT with refresh token rotation**, with the following specifics:

- **Access token:** JWT, RS256-signed (asymmetric — allows future microservice auth without sharing secret), 15-minute expiry. Payload: `user_id`, `workspace_id`, `roles`, `jti` (unique token ID).
- **Refresh token:** Opaque UUID, stored in Redis with 7-day TTL, keyed by `jti`. HttpOnly, Secure, SameSite=Strict cookie.
- **Refresh token rotation:** Each use of the refresh token issues a new refresh token and invalidates the old one (detect token reuse attacks).
- **Revocation:** On logout, add the access token `jti` to a Redis deny-list with TTL matching remaining token lifetime. Delete the refresh token from Redis.
- **Frontend:** NextAuth.js v5 handles the login flow and stores the access token in memory (not localStorage). The `ky` HTTP client attaches the Bearer token to every request and handles 401 → refresh automatically.
- **Worker auth:** The ARQ worker calls internal use cases directly (in-process), not via HTTP, so it does not need token authentication.

### FastAPI middleware

```python
# core/security.py
# JWTBearer dependency: validates RS256 signature, checks deny-list in Redis
# Attached to all protected routers via router-level dependency
```

### Key rotation

- RS256 private key stored as env var (`JWT_PRIVATE_KEY`).
- Public key exposed at `/.well-known/jwks.json` for future service-to-service use.
- Key rotation procedure documented in `docs/runbooks/jwt-key-rotation.md`.

## Consequences

**Positive**
- No per-request DB lookup for the common case (signature validation is CPU-only).
- Scales horizontally without shared session state.
- Refresh token rotation detects and blocks token theft.

**Negative / trade-offs**
- Access tokens live up to 15 minutes after revocation (mitigated by short expiry and deny-list).
- RS256 key management adds operational complexity vs HS256 (mitigated by env var storage).
- Refresh token Redis dependency means Redis availability is required for login flows.

## Environment variables added

```
JWT_PRIVATE_KEY=       # RS256 PEM private key (multiline, base64-encoded in env)
JWT_PUBLIC_KEY=        # RS256 PEM public key
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRE_DAYS=7
```
