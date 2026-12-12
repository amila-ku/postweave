# ADR-016: Post for Me as the Social Provider, with Per-Channel Provider Routing

**Status:** Accepted
**Date:** 2026-12-13
**Deciders:** Engineering Lead

---

## Context

Phase 1 ships only the direct X/Twitter integration. Instagram, Facebook and
TikTok publishing are blocked on approvals we don't control: Meta app review
(business verification + permission review) and TikTok's Content Posting API
audit (ADR-013: 2–4 weeks). Each direct integration also means owning a
platform app, its token-refresh lifecycle and its publishing quirks.

[Post for Me](https://www.postforme.dev) is one REST API over Instagram,
Facebook, TikTok (+ Business), X, YouTube, LinkedIn, Threads, Bluesky and
Pinterest. Its **Quickstart** project mode uses Post for Me's own approved
platform apps ("system credentials"), so connecting a customer account needs
no app review on our side. The API reference is vendored at
[`docs/vendor/postforme-openapi.yaml`](../vendor/postforme-openapi.yaml).

An earlier Outstand-based draft (never merged; kept in a git stash) replaced
the per-platform gateways outright, which would have made returning to direct
integrations a rewrite. This ADR keeps the direct path open.

## Decision

### 1. Route by provider per channel, not per platform

- `channels.provider` is `direct` | `postforme` (free `String(20)`, so another
  provider needs no migration). `channels.provider_account_id` holds the Post
  for Me social-account id (`spc_...`).
- Gateways are registered by `(provider, platform)` in
  `channels/shared/interface_adapters/factory.py`. Every platform has a
  `direct` gateway (X real; Instagram/Facebook/TikTok placeholders that raise)
  and a `postforme` gateway (`PostForMeGateway`, one class for all platforms).
- **New connections** use `CHANNEL_PROVIDER_ROUTING` (setting, default:
  `twitter → direct`, `instagram/facebook/tiktok → postforme`).
- **Existing channels** (publish, disconnect, refresh) use the provider stored
  on their row. Changing routing never breaks a connected channel.
- The scheduler resolves `ChannelRoute(platform, provider)` and asks the
  channels dispatcher for the gateway. It never names a gateway class.

### 2. X/Twitter stays direct

The direct X integration already works. Post for Me is registered for
`twitter` too, but routing keeps X on `direct`.

### 3. Connect flow (Quickstart)

1. `POST /channels/{platform}/connect` → `POST /v1/social-accounts/auth-url`
   with `external_id = "postweave-ws:<workspace_id>"` (from the JWT, never the
   browser) and `permissions: ["posts", "feeds"]`.
2. Post for Me runs the platform OAuth, then redirects to the project redirect
   URL set in its dashboard: `<frontend>/channels/postforme/return`, adding
   `provider`, `isSuccess`, `accountIds` and `error`.
3. The return page calls `POST /channels/{platform}/sync`. The backend lists
   `GET /v1/social-accounts?platform=…&external_id=<workspace tag>`, re-checks
   the tag on every row, and upserts `Channel` rows. The URL's `accountIds` are
   never trusted.

For provider-managed rows the NOT NULL encrypted `access_token` column holds
the provider account id as a sentinel. `refresh_token` and `token_expires_at`
stay NULL, so the daily refresh cron skips them. Post for Me refreshes
platform tokens itself. We never read or store the tokens its list responses
include.

### 4. Publishing

Our scheduler stays the source of truth for timing. At the due time the
gateway:

1. Reuses `post_channels.provider_post_id`, or finds an earlier attempt via
   `GET /v1/social-posts?external_id=<post_channel_id>`, or creates
   `POST /v1/social-posts` with **no `scheduled_at`** (publish now),
   `external_id = <post_channel_id>`, and optional per-platform options taken
   from `post.content[<platform>]["postforme"]` → `platform_configurations`.
2. Persists `provider_post_id` before polling, and returns it on
   `PublishResult.provider_post_id` (a new optional field), so the scheduler
   keeps it even when an attempt times out.
3. Polls `GET /v1/social-post-results?post_id=…&social_account_id=…` (default
   120 s budget). A timeout returns `retry_after=60`.

Media must be public HTTPS URLs (`MediaAsset.cdn_url`). Post for Me's own
upload endpoint is not used.

### 5. Webhooks

`POST /api/v1/channels/postforme/webhook`. Post for Me authenticates with a
static shared secret in the `Post-For-Me-Webhook-Secret` header (not an HMAC).
We compare it in constant time and fail closed (401 bad secret, 503 when
unconfigured). Subscribed events:

- `social.post.result.created` → `PostResultEvent` → post-channel row marked
  PUBLISHED or FAILED.
- `social.account.updated` with `status = disconnected` → `AccountLostEvent` →
  channel NEEDS_RECONNECT.

Translation is vendor-specific (`postforme_webhook.py`). The state changes
live in the provider-neutral `ReconcileProviderEventUseCase`, which is
idempotent and resolves rows only by ids we stored. Raw payloads are never
logged, because account events contain tokens.

## Quickstart vs. own app credentials

| | Quickstart (chosen now) | Own app credentials in Post for Me |
|---|---|---|
| Platform app review | None on our side | We need our own approved apps |
| Consent screen shows | Post for Me's app | Our app |
| Redirect URL | One per project, set in dashboard; `redirect_url_override` rejected | Per request (`POSTFORME_REDIRECT_URL_OVERRIDE`) |
| Tokens portable to a direct integration | No: issued to Post for Me's client id | Yes: issued to our client id |
| X tokens visible via API | No | Yes |

Both modes are supported. Leave `POSTFORME_REDIRECT_URL_OVERRIDE` empty on
Quickstart.

## Moving a platform to a direct integration later

1. Implement the `("direct", <platform>)` gateway (the placeholder file) on
   the pattern of `twitter_gateway.py`: OAuth, refresh, publish.
2. Set `CHANNEL_PROVIDER_ROUTING[<platform>] = "direct"`. New connections go
   direct immediately.
3. Existing Post for Me channels keep publishing through Post for Me. Prompt
   their owners to reconnect. The direct OAuth callback revives the same
   `Channel` row (matched by workspace + platform + external account id) and
   flips its `provider` to `direct`.
4. Once no channels reference `postforme` for that platform, disconnect them
   at Post for Me.

**Shortcut:** if a platform was connected under *our own* app credentials in
Post for Me, its tokens are issued to our client id. A migration job can read
them from `GET /v1/social-accounts` once and store them encrypted, so users
don't have to reconnect. Quickstart tokens can't be moved this way.

## Consequences

- Meta app review and the TikTok audit no longer block IG/FB/TikTok launch.
  ADR-013's direct-TikTok plan is deferred, not discarded: its notes apply
  when the direct gateway is built.
- **Vendor dependency and per-post cost.** Post for Me holds the tokens for
  routed platforms. The exit path is the procedure above.
- **One API key sees every workspace.** Isolation depends on the backend
  always deriving the `external_id` tag from the authenticated workspace.
  `list_accounts` re-checks the tag even though the API filters by it.
- **One account, one workspace.** Post for Me refuses to reconnect an account
  that already has a different `external_id`. The return page explains this
  to the user.
- **No OAuth `state` round-trip on Quickstart.** The fixed redirect URL can't
  carry our state, so a user could be tricked into completing an auth URL
  generated for someone else's workspace. They still have to log in and
  consent on the platform's screen, and the account then appears in the
  attacker's workspace. With own credentials, encode a signed nonce in
  `redirect_url_override` and check it in sync. Tracked as a follow-up.
- **Known async seam.** A poll timeout is a terminal failure for the
  scheduler. The webhook later flips the channel row to PUBLISHED, but a
  parent `Post` already finalized FAILED stays FAILED (Post only allows
  PUBLISHING → PUBLISHED). The channel row is the source of truth.
- The `INSTAGRAM_*` / `FACEBOOK_*` / `TIKTOK_*` env vars are unused until the
  matching direct gateway is built.
