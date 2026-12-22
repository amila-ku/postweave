# Post for Me integration: actions

Branch: `feat/postforme-integration` (commit `31a5747`).
Background and design: [docs/adr/016-postforme-provider.md](../adr/016-postforme-provider.md).

Steps are listed in the order to do them. **Who** says whether it's code
work or a person in a dashboard.

---

## 1. Now: before the first live test

| # | Action | Who | Done when |
|---|---|---|---|
| 1.1 | ~~Put the Post for Me API key in `.env` (`POSTFORME_API_KEY`)~~ | You | ✅ Done |
| 1.2 | In the Post for Me dashboard, confirm the project is a **Quickstart** project (it uses Post for Me's own platform apps) | You | Dashboard shows system credentials for IG/FB/TikTok | ✅ Done |
| 1.3 | In the Post for Me dashboard, set the project **redirect URL** to `http://localhost:3000/channels/postforme/return` | You | Saved in dashboard |
| 1.4 | Leave `POSTFORME_REDIRECT_URL_OVERRIDE` **empty** in `.env` (Quickstart rejects overrides) | You | ✅ Done |
| 1.5 | Set `R2_PUBLIC_CDN_URL` so media has a public HTTPS URL (Post for Me downloads media from that URL) | You | Uploaded media URLs start with `https://` |
| 1.6 | From the **repo root**, start the database and build the images: `docker compose up -d --build postgres redis` then `docker compose build backend` | You | ✅ Done |
| 1.7 | Run the migration **inside the backend container** (it reads the root `.env`, and `postgres` only resolves inside Docker): `docker compose run --rm backend alembic upgrade head` | You | ✅ Done (`b1postforme01 (head)`) |
| 1.8 | Start the rest of the stack: `docker compose up -d`. API, **worker** and frontend must all run | You | `curl localhost:8000/healthz` is OK and `docker compose logs worker` shows it started |

## 2. Now: first end-to-end test (local)

| # | Action | Who | Done when |
|---|---|---|---|
| 2.1 | Channels page → connect **Instagram** (professional account). You should land on `/channels/postforme/return`, then go back to Channels | You | Instagram card shows connected |
| 2.2 | Schedule a post to Instagram with one image, 2–3 minutes out | You | Post shows **Published** with a link |
| 2.3 | Repeat 2.1–2.2 for **Facebook** (Page) and **TikTok** (video) | You | All three published |
| 2.4 | Confirm **X/Twitter** still connects and publishes directly (it doesn't go through Post for Me) | You | Tweet published |
| 2.5 | Report any failure with the `post_channels.last_error` text | You → engineer | — |

> Without a webhook (step 3), results come back by polling only, which
> takes up to 2 minutes per post. That is enough for this test.

## 3. Before deploying to staging or production

| # | Action | Who | Done when |
|---|---|---|---|
| 3.1 | Push the branch and open a PR into `main`; review and merge | Engineer | Merged |
| 3.2 | Change the Post for Me redirect URL to the **production frontend**: `https://<app-domain>/channels/postforme/return` | You | Saved in dashboard |
| 3.3 | Create the **webhook** (dashboard or `POST /v1/webhooks`). URL: `https://<api-domain>/api/v1/channels/postforme/webhook`. Events: `social.post.result.created`, `social.account.updated` | You | Webhook listed in dashboard |
| 3.4 | Put the webhook's returned `secret` in `POSTFORME_WEBHOOK_SECRET` in the production secrets (until then the endpoint returns 503 and refuses all events) | You | Test event returns 200 |
| 3.5 | Add `POSTFORME_API_KEY`, `POSTFORME_WEBHOOK_SECRET` and `CHANNEL_PROVIDER_ROUTING` to the deployment's secret store (never the frontend) | Engineer | Present in staging + prod |
| 3.6 | Run `alembic upgrade head` as part of the deploy | Engineer | Migration applied in each environment |
| 3.7 | Repeat the end-to-end test from section 2 on staging | You | All four platforms published |
| 3.8 | Check Post for Me pricing / post limits against expected launch volume | You | Plan chosen |

## 4. Soon after launch: follow-ups (code)

| # | Action | Why | Priority |
|---|---|---|---|
| 4.1 | Add a signed nonce to the connect flow once a platform uses **own credentials** (`redirect_url_override` can carry it) | Quickstart can't carry our OAuth `state`. A user could be tricked into connecting their account to someone else's workspace | Medium |
| 4.2 | Fix the parent post staying **FAILED** after a late webhook success (poll timeout, then webhook says published) | Calendar shows "failed" for a post that actually went out | Medium |
| 4.3 | Show a "Reconnect" prompt in the UI for channels in `NEEDS_RECONNECT` | Post for Me disconnections arrive by webhook, and users need to see them | Medium |
| 4.4 | Expose per-platform options in the composer (TikTok privacy, Instagram Reels/Story placement). The backend already reads `post.content[<platform>]["postforme"]` | Today posts use Post for Me defaults | Low |
| 4.5 | Fix the frontend ESLint config (it crashes on load, independently of this change) | Lint isn't running on the frontend | Low |
| 4.6 | Merge the two `PublishResult` classes (scheduler + channels) into one shared type | Existing seam noted in HANDOFF | Low |

## 5. Later: when a platform's own app approval comes through

Do this per platform (Instagram, Facebook, TikTok), whenever its approval lands:

1. **Optional, avoids reconnects:** switch that platform in Post for Me from
   Quickstart to **your own app credentials** first. New tokens are then
   issued to your app and can be moved into Postweave later without users
   reconnecting.
2. Implement the direct gateway in
   `backend/modules/channels/<platform>/interface_adapters/<platform>_gateway.py`
   (currently a placeholder), following `twitter_gateway.py`.
3. Set `CHANNEL_PROVIDER_ROUTING` for that platform to `"direct"` and deploy.
   New connections go direct from then on.
4. Ask existing users of that platform to reconnect. Their channel switches
   to direct automatically.
5. When no channels on that platform still use Post for Me, disconnect them
   in Post for Me.

For TikTok, the app review (ADR-013) takes 2–4 weeks. Start it about a month
before you want to go direct.

## 6. Housekeeping

| # | Action | When |
|---|---|---|
| 6.1 | Drop the leftover stash of the abandoned first attempt: `git stash drop stash@{1}` | Any time |
| 6.2 | Decide whether to keep the Outstand stash (`stash@{0}`) or drop it | After Post for Me is live |
| 6.3 | Delete the old empty branches `feat/outstand-integration` and `task/build-outstand-social-integratio-2b2bb3` | After 6.2 |
