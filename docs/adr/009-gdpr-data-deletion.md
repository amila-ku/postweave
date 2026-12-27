# ADR-009: GDPR Compliance and Data Deletion Flows

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Major — deferred to Phase 6 but data model being designed now

---

## Context

The platform stores:
- OAuth access tokens and refresh tokens (grant access to users' social accounts)
- Post content and media assets
- Analytics data (engagement metrics)
- User PII (email, name, profile data from OAuth)

GDPR Article 17 (Right to Erasure) and similar regulations (CCPA, etc.) require the ability to delete all user data on request. Designing for deletion after the data model is built is significantly more expensive than designing for it upfront, particularly given soft-delete patterns, audit trails, and foreign key relationships.

## Decision

### Soft delete + scheduled hard delete pattern

All user-content tables use soft deletes (`deleted_at: datetime | None`). A `deletion_scheduled_at: datetime | None` field enables scheduled hard deletion after a grace period.

```
deletion_scheduled_at IS NULL      → active record
deletion_scheduled_at IS NOT NULL  → pending hard deletion (grace period)
deleted_at IS NOT NULL             → soft deleted (user-visible deletion done)
```

Grace period: **30 days** (allows account recovery and audit).  
After grace period: nightly `HardDeleteExpiredDataJob` purges all rows where `deletion_scheduled_at <= now()`. Soft delete sets `deletion_scheduled_at = deleted_at + 30 days`, so this is 30 days after deletion. *(Corrected in #71: the earlier wording, `< now() - 30 days`, would have meant 60 days.)* The scheduler leader enqueues the job at 03:00 UTC (`gdpr_purge_job`, ADR-005 implementation notes).

### `DeleteWorkspaceUseCase` — Phase 1 scope

This use case must be built in Phase 1 alongside the `Workspace` module:

```python
# Execution order within the use case:
# 1. Revoke OAuth tokens with each platform's revocation endpoint
#    (Instagram: DELETE /me/permissions, Facebook: DELETE /{user-id}/permissions,
#     TikTok: POST /oauth/revoke, Twitter: POST /2/oauth2/revoke)
# 2. Delete encrypted token storage from Channel records
# 3. Set deletion_scheduled_at on all workspace Posts, Channels, MediaAssets
# 4. Enqueue R2 media deletion job for all workspace MediaAssets (async)
# 5. Set deleted_at on WorkspaceMember records
# 6. Set deleted_at on Workspace record
# 7. Emit WorkspaceDeleted domain event (triggers audit log entry)
```

### `DeleteUserAccountUseCase`

Separate from workspace deletion. Handles users who want to delete their account but are members of shared workspaces:
1. Remove user from all workspaces where they are not the owner.
2. For workspaces they own: require transfer of ownership or workspace deletion first.
3. Delete user PII (name, email, profile image URL).
4. Retain anonymised records where legally required (billing receipts — replace name/email with `[deleted]`).

### Soft delete query filter

All repository queries must filter `deleted_at IS NULL` by default. This is enforced via a SQLAlchemy query filter applied at the base repository class level — individual queries must explicitly opt-in to include deleted records (admin use only).

### GDPR data export (Right of Access — Article 15)

`ExportWorkspaceDataUseCase` — Phase 3 scope:
- Generates a JSON export of all workspace data (posts, channels metadata without tokens, analytics).
- Excludes encrypted OAuth tokens (not exportable — security risk).
- Delivered as a download via a pre-signed R2 URL, expires after 24 hours.

### Data retention limits

| Data type | Retention | Reason |
|---|---|---|
| Post content + metadata | Indefinite (until deletion request) | Core product value |
| Analytics raw data | 24 months rolling | Storage cost |
| OAuth tokens | Until channel disconnected or account deleted | Functional requirement |
| Audit logs | 7 years | Legal / compliance |
| Session/JWT deny-list | Token TTL only | No longer needed after expiry |

## Consequences

**Positive**
- Deletion is a first-class use case, not an afterthought.
- OAuth token revocation on account deletion is a security requirement — this ensures it happens.
- Grace period prevents accidental permanent deletion.

**Negative / trade-offs**
- `deletion_scheduled_at` adds a column to every user-content table — add to base migration.
- All repository `find*` queries must include `deleted_at IS NULL` — enforce at base class level, not per-query.
- OAuth token revocation endpoints may fail (platform unavailable) — log failures but do not block the deletion flow. Tokens will naturally expire; the important thing is we stop using them.
