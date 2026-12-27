# ADR-007: OAuth Token Proactive Refresh Scheduling

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Major — "before expiry" stated as goal but no mechanism defined

---

## Context

The original plan correctly stated tokens should be refreshed proactively before expiry. However, no mechanism was defined. Token expiry windows by platform:

| Platform | Token type | Expiry |
|---|---|---|
| Instagram | Long-lived user token | 60 days |
| Facebook | Long-lived page token | 60 days (some are never-expiring) |
| TikTok | Access token | 24 hours; Refresh token: 365 days |
| Twitter | Access token | Varies (can be long-lived with `offline.access` scope) |

TikTok's 24-hour access token expiry is the most demanding — tokens must be refreshed at least daily (the job runs every 4 hours; see the amendment below).

Discovering a stale token at publish time means a post fails silently unless there is a recovery flow. The user-facing impact is a missed scheduled post.

## Decision

### Proactive refresh job

Add `TokenRefreshJob` to the `scheduler` module. This job runs as a **daily ARQ scheduled task** (not on the APScheduler poll cycle — it is enqueued once per day by the scheduler leader).

> **Amended (#54): runs every 4 hours, not daily.** TikTok access tokens last 24 hours and the TikTok pass only picks up tokens expiring within 4 hours. A daily run would therefore miss most TikTok tokens, which would expire between runs. The scheduler leader runs the refresh pass at fixed UTC hours (00:00, 04:00, …), so restarts don't push it back. Other platforms are unaffected: a refreshed token is no longer within the 7-day window, so later runs skip it.
>
> **TikTok window widened from 4 to 6 hours.** With a window equal to the cadence, a token expiring just after one run is only caught by the next run moments before it expires. A 6-hour window gives every token at least 2 hours of slack. Keep `TIKTOK_REFRESH_WINDOW_HOURS` greater than the cadence.

```python
# modules/scheduler/use_cases/refresh_expiring_tokens.py

REFRESH_WINDOW_DAYS = 7   # Refresh tokens expiring within 7 days
TIKTOK_REFRESH_WINDOW_HOURS = 6  # TikTok: refresh tokens expiring within 6 hours (was 4, see amendment)

async def execute(self) -> None:
    channels = await self._channel_repo.find_expiring_soon(
        within_days=REFRESH_WINDOW_DAYS
    )
    for channel in channels:
        await self._token_refresh_queue.enqueue(channel.id)
```

### Per-channel refresh use case

`RefreshChannelTokenUseCase`:
1. Load channel, decrypt current token.
2. Call platform's token refresh endpoint via the `ChannelPublisherPort.refresh_token()` method.
3. On success: encrypt and store new token, update `token_expires_at`.
4. On failure: emit `TokenRefreshFailed` domain event → triggers notification use case.

### Failure handling

`TokenRefreshFailed` domain event triggers:
1. In-app notification to all workspace owners (via a `NotificationPort`).
2. Email notification (via `EmailPort`).
3. Channel status updated to `NEEDS_RECONNECT`.
4. Any posts scheduled for that channel in the next 24 hours are flagged as `AT_RISK` in the UI.

### TikTok special handling

TikTok's 24-hour access token requires a more aggressive strategy:
- Refresh window: 6 hours before expiry (not 7 days); originally 4, widened with the 4-hourly run (#54).
- The 4-hourly job is supplemented by a check before every publish operation — if the TikTok token expires within 30 minutes of a scheduled post, refresh immediately before publishing.

### Token refresh as part of Phase 1

Token refresh scheduling is **Phase 1 scope**, not Phase 2. Without it, all connected channels will have stale tokens within days of the platform launching.

## Consequences

**Positive**
- Posts are never blocked by token expiry under normal operation.
- Users are notified 7 days before a token expires — time to reconnect without disruption.
- TikTok's aggressive expiry is handled explicitly rather than discovered at publish time.

**Negative / trade-offs**
- The periodic refresh job adds scheduler complexity.
- Notification infrastructure (email, in-app) must exist before token refresh is fully valuable — build `NotificationPort` stub in Phase 1 and implement in Phase 2.
