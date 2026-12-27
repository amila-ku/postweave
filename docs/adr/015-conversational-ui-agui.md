# ADR-015: Conversational UI Architecture and AG-UI / A2UI Protocol

**Status:** Accepted  
**Date:** 2025-01-15  
**Deciders:** Engineering Lead + UI Design Engineer  
**Supersedes:** Nothing — new decision  
**Affects:** ADR-002 (pipeline), ADR-004 (media), ADR-006 (rate limits), ADR-008 (timezones), ADR-011 (Redis), ADR-014 (load testing)

---

## Context

The original CLAUDE.md specified a standard form-based post composer (PostEditor component, React Hook Form, static page). After the UI design review, the decision was made to replace this with a **chat-first conversational interface** where the user interacts with a Claude-powered agent to create and schedule posts.

Two protocol standards were evaluated for the agent-to-UI communication layer:

**Option A — Custom WebSocket protocol**  
Build a bespoke event schema. Full control, no external dependencies.  
Cons: significant design and maintenance burden; no ecosystem tooling.

**Option B — AG-UI Protocol + A2UI component format**  
AG-UI (github.com/ag-ui-protocol/ag-ui): an open protocol for streaming agent events to frontend clients. Defines a typed event vocabulary (RUN_STARTED, TEXT_MESSAGE_CONTENT, TOOL_CALL_START, STATE_SNAPSHOT, STATE_DELTA, RUN_FINISHED, etc.) over SSE or WebSocket.  
A2UI (github.com/google/A2UI): a declarative JSON component format for agent-generated UIs. The agent emits JSON describing component intent; the frontend renderer maps type names to registered React components.  
Cons: AG-UI is a relatively new protocol; A2UI is at v0.8.

**Option C — LLM-generated raw HTML/JSX streamed to frontend**  
Agent produces markup directly.  
Rejected immediately — severe XSS security risk; no structured event model.

## Decision

**Option B — AG-UI Protocol over SSE + A2UI declarative component format.**

The combination of AG-UI's structured event stream and A2UI's server-side component description satisfies all requirements:
- Agent streams text and rich UI components in a single SSE stream.
- Frontend is always in control of what gets rendered (allowlist model).
- Component state updates efficiently via JSON Patch (RFC 6902) STATE_DELTA events.
- `@ag-ui/client` and `@ag-ui/react` provide typed event parsing — no bespoke parsing code.

Post creation is the **primary UX entry point** — `/compose` is the default landing page after login, not a dashboard.

---

## Architecture

### Event Flow

```
User message
  → POST /api/v1/compose/stream
    (JWT Bearer required, Content-Type: application/json, Accept: text/event-stream)
  → ComposeAgent (FastAPI + Anthropic SDK with tool use)
  → SSE stream: sequence of AG-UI events
  → @ag-ui/client parses events → dispatches to AgUiRenderer
  → Text events   → streamed into ChatMessage bubble
  → TOOL_CALL     → A2uiRegistry looks up type → mounts React component inline
  → STATE_DELTA   → fast-json-patch applied to component props
  → User action   → component emits event → POST back to agent (new turn)
  → "Schedule"    → CreateAndSchedulePostUseCase called
  → Calendar TanStack Query cache invalidated
```

### AG-UI Event Types

| Event | Direction | Frontend action |
|---|---|---|
| `RUN_STARTED` | Agent → client | Show typing indicator |
| `TEXT_MESSAGE_CONTENT` | Agent → client | Stream text into current bubble |
| `TOOL_CALL_START` | Agent → client | Mount component via A2uiRegistry |
| `TOOL_CALL_END` | Agent → client | No-op (component already live) |
| `STATE_SNAPSHOT` | Agent → client | Replace component props entirely |
| `STATE_DELTA` | Agent → client | Apply JSON Patch to component props |
| `RUN_FINISHED` | Agent → client | Enable actions, hide typing indicator |
| `RUN_ERROR` | Agent → client | Show error bubble, re-enable input |
| `component_event` | Client → agent | User action on an AG-UI card |

### A2UI Component Catalog (allowlist)

The `A2uiRegistry.tsx` maps type names to React components. This is a **hard allowlist** — unknown types are rejected and logged, never rendered. No default/catch-all handler. Additions require updating this ADR.

| Type | Component | Purpose |
|---|---|---|
| `PlatformPicker` | `PlatformPicker.tsx` | Multi-select channel chips; emits `platform_selected` |
| `PostComposer` | `PostComposer.tsx` | Tiptap editor, char counters, media dropzone, datetime |
| `TimeSlotSuggestion` | `TimeSlotSuggestion.tsx` | AI best-time slots with engagement score bars |
| `PostPreview` | `PostPreview.tsx` | Platform-accurate post preview per channel |
| `MediaPicker` | `MediaPicker.tsx` | R2 asset browser + react-dropzone; validates per platform |
| `ScheduleConfirmation` | `ScheduleConfirmation.tsx` | Post-schedule summary with edit/reschedule/cancel |

### $ref Reactive Bindings

Component props may reference another component's state using `$ref:` syntax:
```json
{ "platforms": "$ref:platform-picker-01.selected" }
```
`AgUiRenderer` resolves these bindings reactively when the referenced component's state changes (e.g. `PostComposer` char limits update when `PlatformPicker` selection changes).

### Backend: ComposeAgent (Clean Architecture)

```
modules/compose/
├── entities/
│   ├── compose_session.py     # ComposeSession, ChatMessage, SessionStatus
│   └── exceptions.py
├── use_cases/
│   ├── ports.py               # LLMPort(ABC), ComposeSessionRepositoryPort(ABC)
│   └── run_compose_turn.py    # RunComposeTurnUseCase
├── interface_adapters/
│   ├── anthropic_llm.py       # LLMPort → Anthropic SDK with tool use
│   ├── agui_emitter.py        # Builds AG-UI SSE event dicts
│   ├── session_repository.py  # Stores session messages in Redis (TTL 24h)
│   └── controllers.py
└── frameworks/
    ├── router.py              # GET /api/v1/compose/stream (SSE, JWT required)
    └── dependencies.py
```

**Agent tools** (LLM tool use definitions):
- `render_platform_picker(available, selected)` → `PlatformPicker`
- `render_post_composer(platforms, draft, suggested_time, char_limits)` → `PostComposer`
- `suggest_time_slots(platform, workspace_id)` → queries analytics → `TimeSlotSuggestion`
- `preview_post(platform, content, media_asset_ids)` → `PostPreview`
- `schedule_post(post_data)` → calls `CreateAndSchedulePostUseCase` → `ScheduleConfirmation`

### Frontend: Compose Session State (Zustand)

```typescript
// stores/compose-store.ts
interface ComposeStore {
  sessionId: string | null;
  messages: ChatMessage[];
  mountedComponents: Map<string, A2UiComponent>;
  componentStates: Map<string, Record<string, unknown>>;
  isStreaming: boolean;
  error: string | null;
  startSession(): void;
  appendMessage(msg: ChatMessage): void;
  mountComponent(component: A2UiComponent): void;
  applyStateDelta(id: string, patch: Operation[]): void;
  setError(msg: string): void;
  reset(): void;
}
```

Session state lives in Zustand (client-side). Session messages are also persisted to Redis on the backend (TTL 24h) so a page refresh does not lose the conversation.

### SSE Reconnection

Frontend reconnects on disconnect with exponential backoff: 100ms → 200ms → 400ms. After 3 consecutive failures, display a `RUN_ERROR` state and re-enable the input bar. Do not attempt infinite reconnects.

---

### Scheduling from the compose agent (added for #13)

- **Rules live in the posts module.** `CreateAndSchedulePostUseCase` owns account selection (`entities/channel_targeting.py`), per-platform text limits and media rules (`entities/publish_rules.py`), and the transaction. Compose keeps a thin bridge, so the same rules can serve the HTTP API (#53).
- **Own transaction per call.** FastAPI closes request-scoped dependencies before a streaming body runs, so tools can't use `get_db_session`. `PostingUnitOfWork.begin()` opens `core.db.session_scope()`: create, schedule and media linking commit together or not at all.
- **Account selection.** One active account per requested platform is used automatically. Several mean the agent must ask and pass `channel_ids`. None, or only ones needing reconnect, fail the whole request; there is never a partial schedule. Instagram and TikTok require media.
- **Idempotency.** Key = sha256(workspace, compose session, per-platform normalized text, channels, media, UTC time), stored in Redis (`posts:idem:*`: pending 60 s, done 24 h). An identical repeat returns the existing post. The bridge runs the use case under `asyncio.shield`, so a client disconnect can't stop it between commit and recording the key. Remaining gap: a process crash in that window allows one duplicate after 60 s, which a DB unique column would close.
- **Per-turn context.** Chat history replays text only, so each turn sends a second, uncached system block (after the cached prompt) with the current time, workspace timezone, accounts, media picked in the session, and posts already scheduled. Scheduled posts are saved to the session immediately, not only at turn end.
- **Publish now (added in #64).** There is no immediate-publish path: "now" means `schedule_post` with a time two minutes ahead, after the user confirms. That leaves room for turn latency (`Post.schedule` only requires a future time), and the post publishes when the scheduler poller picks it up (#54). The agent asks "now or later?" before showing time slots, unless the user already gave a time.
- **Composer state in the per-turn context (added in #64).** The latest `PostComposer`'s text and time go into the per-turn block, so the agent schedules what the user sees, not its own earlier draft. A picked time slot sets the composer's `scheduled_at`. The card sends `scheduled_at` only when its own time field changes, so a text edit can't revert a slot pick. The user's newest chat instruction overrides both.
- **Errors.** Tools return a `DomainError`'s `detail` (written to be shown to users) and a generic message for anything else. Raw exception text never reaches the model.

## Design System Decisions (companion to this ADR)

See `CLAUDE.md §17` for the full design token specification.

**Primary colour:** `brand-400` (`#7F77DD`) for all interactive elements (buttons, links, focus rings, active states). Never use Tailwind `purple-*`, `indigo-*`, or `violet-*` — use `brand-*` tokens only.

**Chat bubble styles:**
- AI: `bg-gray-100 text-gray-900 rounded-lg rounded-tl-sm`
- User: `bg-brand-400 text-white rounded-lg rounded-tr-sm`
- AG-UI card: `bg-white border border-gray-200 rounded-lg p-4 mt-2`

**Default landing page:** `/compose` — the conversational composer, not a dashboard. Rationale: the primary job-to-be-done is creating posts; everything else is secondary.

---

## New Environment Variables

```
# Compose agent
ANTHROPIC_API_KEY=              # Anthropic SDK — already needed for future AI features
COMPOSE_SESSION_TTL_HOURS=24    # Redis TTL for compose session message history
```

---

## Security Considerations

- The `/api/v1/compose/stream` endpoint requires JWT Bearer auth — never public.
- `A2uiRegistry.tsx` allowlist prevents agent from injecting arbitrary UI. Unknown types are logged and rejected.
- Component events from the frontend are validated server-side against expected schemas before being passed to the LLM.
- Session messages stored in Redis are scoped by `session_id` which is tied to the authenticated `user_id`.
- The agent (LLM) never directly writes to the database. It calls `schedule_post()` which invokes `CreateAndSchedulePostUseCase` through the normal CA port/adapter path.

---

## Consequences

**Positive**
- Conversational UX dramatically lowers the cognitive load of scheduling across 4 platforms.
- AG-UI/A2UI separation: backend controls *what* to render; frontend controls *how* — secure by design.
- Compose session persisted to Redis means refresh-safe conversations.
- Standard protocol (`@ag-ui/client`) — typed parsing, community-maintained.

**Negative / trade-offs**
- `ANTHROPIC_API_KEY` is now a runtime dependency for the compose feature — cost per compose session.
- AG-UI is relatively new (v0.x at time of writing) — pin version, monitor for breaking changes.
- A2UI is at v0.8 — the JSON schema may evolve. Implement an in-house renderer against the spec rather than waiting for a stable SDK.
- Compose session state in Zustand + Redis duplicates state — keep them in sync via the `session_id`.
- SSE long-lived connections require server-side connection management — monitor with `compose.active_sessions` OTel gauge.

## Action Items

- [ ] Add `ANTHROPIC_API_KEY` and `COMPOSE_SESSION_TTL_HOURS` to `.env.example`.
- [ ] Create `modules/compose/` following the CA folder layout above.
- [ ] Implement `A2uiRegistry.tsx` with the 6 initial components.
- [ ] Add `compose.active_sessions` gauge to OTel instrumentation.
- [ ] Add Playwright E2E tests for compose flow (see `CLAUDE.md §16.8`).
- [ ] Add `npm run test:e2e -- --grep compose` to CI pipeline (ADR-002).
- [ ] Pin `@ag-ui/client` and `@ag-ui/react` versions in `package.json`.
