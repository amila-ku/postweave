# ADR-013: TikTok Integration Scope and App Review Requirements

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Minor — original plan understated TikTok platform complexity

---

## Context

The original plan noted TikTok as "video-only platform — validate media type" with a simple direct post vs chunked upload split at 4MB. TikTok's platform has significantly more complexity than this implies, particularly around the app review process and account type distinctions, that affect the development timeline.

## Decision

### App review — initiate in Phase 1

TikTok Content Posting API access for production requires **TikTok Developer app review**, which can take **2–4 weeks**. This review must be initiated during Phase 1 even though publishing ships in Phase 2. Failure to initiate early means Phase 2 is blocked waiting for TikTok approval.

**Action item for Phase 1 start:**
- [ ] Register TikTok Developer app at developers.tiktok.com.
- [ ] Configure OAuth redirect URI for staging environment.
- [ ] Submit app for Content Posting API access review.
- [ ] Use sandbox/development mode for Phase 1 integration work.

### Account type distinction

TikTok distinguishes between:

| Account type | API access | Posting limit |
|---|---|---|
| Personal (Creator) | Content Posting API | Via Content Posting API |
| Business | Business Content API | Different endpoint, different scopes |

Implement support for both. Store `tiktok_account_type: "creator" | "business"` in the `Channel` entity. The gateway adapter selects the appropriate endpoint based on this field.

### File size limits (verify at implementation time)

TikTok's file size limits change frequently and vary by account type and region. The 4MB direct post threshold in the original plan is outdated. **Do not hard-code file size limits** — fetch them from TikTok's `/v2/post/query/creator/` endpoint at upload time and cache per-token in Redis with a 1-hour TTL.

### Content disclosure requirements

TikTok requires disclosure labels for branded/paid content. The `PostChannel` entity (for TikTok posts) must include:

```python
tiktok_disclosure_type: "PAID_PARTNERSHIP" | "PROMOTIONAL" | None
tiktok_allow_comment: bool = True
tiktok_allow_duet: bool = False
tiktok_allow_stitch: bool = False
```

Surface these options in the post composer UI when TikTok is a selected channel.

### Upload flow

TikTok uses a two-phase upload for all videos (there is no simple direct post for production accounts):

```
1. POST /v2/post/publish/inbox/video/init  → upload_url, publish_id
2. PUT {upload_url} (chunked binary upload, 10MB chunks)
3. POST /v2/post/publish/inbox/video/  → triggers processing
4. Poll GET /v2/post/publish/status/fetch/ until status = "PUBLISH_COMPLETE"
```

The `publish_id` is stored in `PostChannel.platform_post_id` during publishing. Status polling is handled by a separate ARQ job (`PollTikTokPublishStatusJob`) that runs every 30 seconds until the post is confirmed published or fails.

## Consequences

**Positive**
- App review initiated early — won't block Phase 2 delivery.
- Account type distinction handled explicitly rather than causing silent API failures.
- Dynamic file size limit fetching prevents hard-coded limits from becoming stale.

**Negative / trade-offs**
- TikTok's two-phase async publish requires a status polling job — adds scheduler complexity.
- `tiktok_disclosure_type` and other TikTok-specific fields add columns to `PostChannel`.
- Business vs creator API distinction means two code paths in the TikTok gateway adapter.
