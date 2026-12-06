/**
 * Pure AG-UI helpers. No React imports — safe to unit test in node.
 *
 * - `parseSseChunk` splits the SSE wire format into typed events plus an
 *   unprocessed remainder (so the caller can re-feed it on the next chunk).
 * - `applyJsonPatch` wraps `fast-json-patch.applyPatch` immutably.
 * - `reduceSession` is a pure reducer used to drive the Zustand store and to
 *   exercise event flow in tests without spinning up a network.
 */

import { applyPatch, type Operation } from 'fast-json-patch';

import type {
  A2UiComponent,
  AgUiEvent,
  ChatMessage,
} from '@/types/a2ui';

/** SSE chunk parse result. */
export interface SseParseResult {
  events: AgUiEvent[];
  /** Bytes that did not form a complete event yet — feed back on next chunk. */
  remainder: string;
}

/**
 * Split a chunk of SSE wire data into AG-UI events.
 *
 * Events are separated by `\n\n`. Each event line is `data: <json>`. Lines
 * that fail to parse are skipped with a console warning — the caller decides
 * what to do (the store treats this as a RUN_ERROR after backoff exhaustion).
 */
export function parseSseChunk(buffer: string): SseParseResult {
  const events: AgUiEvent[] = [];
  // Normalise CRLF → LF before splitting on the canonical \n\n boundary.
  const normalised = buffer.replace(/\r\n/g, '\n');
  const parts = normalised.split('\n\n');
  // Last element is either the trailing remainder (no \n\n yet) or '' if the
  // buffer ends on a boundary.
  const remainder = parts.pop() ?? '';

  for (const block of parts) {
    if (!block.trim()) continue;
    // An event block may contain multiple `data:` lines (rare). We concat
    // them per the SSE spec.
    const dataLines: string[] = [];
    for (const line of block.split('\n')) {
      if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).replace(/^\s/, ''));
      }
      // Ignore `event:`, `id:`, `:comment` lines — the AG-UI protocol carries
      // the discriminant inside the JSON payload's `type` field.
    }
    if (dataLines.length === 0) continue;
    const raw = dataLines.join('\n');
    if (raw === '[DONE]') continue;
    try {
      const parsed = JSON.parse(raw) as AgUiEvent;
      if (parsed && typeof parsed === 'object' && typeof (parsed as { type?: unknown }).type === 'string') {
        events.push(parsed);
      } else {
        console.warn('[agui] skipping non-AG-UI event payload', raw);
      }
    } catch (err) {
      console.warn('[agui] failed to parse SSE event JSON', err, raw);
    }
  }

  return { events, remainder };
}

/**
 * Apply an RFC 6902 JSON Patch to a props object immutably. Returns the new
 * props object. If the patch is invalid, logs and returns the previous value.
 */
export function applyJsonPatch(
  props: Record<string, unknown>,
  patch: Operation[],
): Record<string, unknown> {
  try {
    // mutateDocument=false guarantees we don't mutate the caller's value;
    // we pass a structured clone for extra safety on older fast-json-patch.
    const cloned = structuredClone(props);
    const result = applyPatch(cloned, patch, /* validate */ true, /* mutate */ true);
    return (result.newDocument ?? cloned) as Record<string, unknown>;
  } catch (err) {
    console.warn('[agui] applyJsonPatch failed — keeping previous state', err);
    return props;
  }
}

/**
 * Immutable session snapshot used by `reduceSession`. The Zustand store keeps
 * the same shape (with `Map`s instead of plain records) so the pure reducer
 * and the live store stay aligned conceptually.
 */
export interface ComposeSession {
  sessionId: string | null;
  messages: ChatMessage[];
  mountedComponents: Record<string, A2UiComponent>;
  componentStates: Record<string, Record<string, unknown>>;
  isStreaming: boolean;
  error: string | null;
  /** Last assistant message id — TEXT_MESSAGE_CONTENT deltas append here. */
  activeAssistantMessageId: string | null;
}

export const EMPTY_SESSION: ComposeSession = {
  sessionId: null,
  messages: [],
  mountedComponents: {},
  componentStates: {},
  isStreaming: false,
  error: null,
  activeAssistantMessageId: null,
};

function uid(prefix: string): string {
  const rnd = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `${prefix}-${ts}-${rnd}`;
}

/**
 * Pure reducer. Given the previous session state and an AG-UI event, returns
 * the next state. Used for unit testing and as the conceptual contract that
 * the Zustand store's action methods must satisfy.
 */
export function reduceSession(state: ComposeSession, event: AgUiEvent): ComposeSession {
  switch (event.type) {
    case 'RUN_STARTED': {
      const activeId = uid('msg');
      const assistantMessage: ChatMessage = {
        id: activeId,
        role: 'assistant',
        content: '',
        createdAt: new Date().toISOString(),
        componentIds: [],
      };
      return {
        ...state,
        isStreaming: true,
        error: null,
        activeAssistantMessageId: activeId,
        messages: [...state.messages, assistantMessage],
      };
    }
    case 'TEXT_MESSAGE_CONTENT': {
      const targetId = event.message_id ?? state.activeAssistantMessageId;
      if (!targetId) {
        // No active bubble — start one. This happens if a stream begins with
        // text before RUN_STARTED (defensive).
        const newId = uid('msg');
        return {
          ...state,
          activeAssistantMessageId: newId,
          messages: [
            ...state.messages,
            {
              id: newId,
              role: 'assistant',
              content: event.delta,
              createdAt: new Date().toISOString(),
              componentIds: [],
            },
          ],
        };
      }
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === targetId ? { ...m, content: m.content + event.delta } : m,
        ),
      };
    }
    case 'TOOL_CALL_START': {
      const newComponents = { ...state.mountedComponents };
      const newStates = { ...state.componentStates };
      const newComponentIds: string[] = [];
      for (const comp of event.payload.components) {
        newComponents[comp.id] = comp;
        newStates[comp.id] = comp.props;
        newComponentIds.push(comp.id);
      }
      // Attach component ids to the active assistant message if there is one.
      const targetId = state.activeAssistantMessageId;
      const messages = targetId
        ? state.messages.map((m) =>
            m.id === targetId
              ? { ...m, componentIds: [...(m.componentIds ?? []), ...newComponentIds] }
              : m,
          )
        : state.messages;
      return {
        ...state,
        mountedComponents: newComponents,
        componentStates: newStates,
        messages,
      };
    }
    case 'TOOL_CALL_END':
      // No-op — component already live.
      return state;
    case 'STATE_SNAPSHOT': {
      return {
        ...state,
        componentStates: {
          ...state.componentStates,
          [event.component_id]: event.props,
        },
      };
    }
    case 'STATE_DELTA': {
      const prev = state.componentStates[event.component_id] ?? {};
      return {
        ...state,
        componentStates: {
          ...state.componentStates,
          [event.component_id]: applyJsonPatch(prev, event.patch),
        },
      };
    }
    case 'RUN_FINISHED':
      return {
        ...state,
        isStreaming: false,
        activeAssistantMessageId: null,
      };
    case 'RUN_ERROR':
      return {
        ...state,
        isStreaming: false,
        activeAssistantMessageId: null,
        error: event.detail ? `${event.message}: ${event.detail}` : event.message,
      };
    default: {
      // Exhaustiveness — unknown event types are dropped intentionally.
      return state;
    }
  }
}
