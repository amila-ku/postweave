/**
 * AG-UI / A2UI shared types (CLAUDE.md §16).
 *
 * The backend emits A2UI payloads inside `TOOL_CALL_START` events. The
 * `AgUiRenderer` resolves `type` against the `A2uiRegistry` allowlist and
 * mounts the matching React component.
 */

import type { Operation } from 'fast-json-patch';

export const A2UI_VERSION = '0.8' as const;

export interface A2UiComponent<P extends Record<string, unknown> = Record<string, unknown>> {
  /** Stable component id — referenced by STATE_DELTA events. */
  id: string;
  /** Registry key. Must match an allowlisted A2uiRegistry entry. */
  type: string;
  /** Props validated per-component by a Zod schema in the registry. */
  props: P;
}

export interface A2UiPayload {
  a2ui_version: typeof A2UI_VERSION;
  components: A2UiComponent[];
}

/** AG-UI SSE event shapes (CLAUDE.md §16.2). */
export type AgUiEvent =
  /** `session_id` (non-spec): the server-assigned compose session for this turn. */
  | { type: 'RUN_STARTED'; run_id: string; session_id?: string }
  | { type: 'TEXT_MESSAGE_CONTENT'; delta: string; message_id?: string }
  | { type: 'TOOL_CALL_START'; payload: A2UiPayload }
  | { type: 'TOOL_CALL_END'; component_id: string }
  | {
      type: 'STATE_SNAPSHOT';
      component_id: string;
      props: Record<string, unknown>;
    }
  | { type: 'STATE_DELTA'; component_id: string; patch: Operation[] }
  | { type: 'RUN_FINISHED'; run_id: string; session_id?: string }
  /** `code` (non-spec): machine-readable reason, e.g. `session_not_found`. */
  | { type: 'RUN_ERROR'; message: string; detail?: string; code?: string };

/** Events emitted from the client back to the agent (CLAUDE.md §16.2). */
export interface ComponentEventPayload<P = unknown> {
  type: 'component_event';
  session_id: string;
  component_id: string;
  event: string;
  payload: P;
}

export type ChatRole = 'user' | 'assistant' | 'system';

export interface ChatMessage {
  id: string;
  role: ChatRole;
  /** Streamed text content. May grow as TEXT_MESSAGE_CONTENT events arrive. */
  content: string;
  createdAt: string;
  /** Optional component IDs that should render below this bubble. */
  componentIds?: string[];
}
