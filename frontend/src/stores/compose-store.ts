/**
 * Compose session store (CLAUDE.md §16.5 / ADR-015).
 *
 * Zustand keeps the live in-memory session. The backend persists messages to
 * Redis under `session_id` (TTL 24h) — refreshing the page should restore
 * the conversation by calling `compose/session/<id>` if we have the id; until
 * that endpoint lands, the store starts blank on mount.
 *
 * Session ids are assigned by the server: a new conversation sends
 * `session_id: null`, and the id arrives on the first `RUN_STARTED`.
 *
 * No persistence here on purpose — sessions are server-authoritative.
 */

import type { Operation } from 'fast-json-patch';
import { create } from 'zustand';

import { applyJsonPatch } from '@/lib/agui-renderer';
import type { A2UiComponent, ChatMessage } from '@/types/a2ui';

function uid(prefix: string): string {
  const rnd = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `${prefix}-${ts}-${rnd}`;
}

export interface ComposeStore {
  // ----- state ----------------------------------------------------------
  sessionId: string | null;
  messages: ChatMessage[];
  mountedComponents: Map<string, A2UiComponent>;
  componentStates: Map<string, Record<string, unknown>>;
  isStreaming: boolean;
  error: string | null;
  /** Last assistant message id — TEXT_MESSAGE_CONTENT deltas append here. */
  activeAssistantMessageId: string | null;

  // ----- actions --------------------------------------------------------
  startSession: () => void;
  setSessionId: (id: string | null) => void;
  appendMessage: (msg: ChatMessage) => void;
  appendDelta: (messageId: string, delta: string) => void;
  setActiveAssistantMessage: (id: string | null) => void;
  mountComponent: (component: A2UiComponent) => void;
  applyStateSnapshot: (id: string, props: Record<string, unknown>) => void;
  applyStateDelta: (id: string, patch: Operation[]) => void;
  setStreaming: (b: boolean) => void;
  setError: (msg: string | null) => void;
  reset: () => void;
}

export const useComposeStore = create<ComposeStore>((set) => ({
  sessionId: null,
  messages: [],
  mountedComponents: new Map(),
  componentStates: new Map(),
  isStreaming: false,
  error: null,
  activeAssistantMessageId: null,

  // A new conversation has no id until the server assigns one.
  startSession: () =>
    set({
      sessionId: null,
      messages: [],
      mountedComponents: new Map(),
      componentStates: new Map(),
      isStreaming: false,
      error: null,
      activeAssistantMessageId: null,
    }),

  setSessionId: (id) => set({ sessionId: id }),

  appendMessage: (msg) =>
    set((state) => ({
      messages: [...state.messages, msg],
      activeAssistantMessageId:
        msg.role === 'assistant' ? msg.id : state.activeAssistantMessageId,
    })),

  appendDelta: (messageId, delta) =>
    set((state) => ({
      messages: state.messages.map((m) =>
        m.id === messageId ? { ...m, content: m.content + delta } : m,
      ),
    })),

  setActiveAssistantMessage: (id) => set({ activeAssistantMessageId: id }),

  mountComponent: (component) =>
    set((state) => {
      const mountedComponents = new Map(state.mountedComponents);
      mountedComponents.set(component.id, component);
      const componentStates = new Map(state.componentStates);
      componentStates.set(component.id, component.props);
      // Attach to active assistant bubble if present.
      const targetId = state.activeAssistantMessageId;
      const messages = targetId
        ? state.messages.map((m) =>
            m.id === targetId
              ? {
                  ...m,
                  componentIds: [...(m.componentIds ?? []), component.id],
                }
              : m,
          )
        : state.messages;
      return { mountedComponents, componentStates, messages };
    }),

  applyStateSnapshot: (id, props) =>
    set((state) => {
      const componentStates = new Map(state.componentStates);
      componentStates.set(id, props);
      return { componentStates };
    }),

  applyStateDelta: (id, patch) =>
    set((state) => {
      const prev = state.componentStates.get(id) ?? {};
      const next = applyJsonPatch(prev, patch);
      const componentStates = new Map(state.componentStates);
      componentStates.set(id, next);
      return { componentStates };
    }),

  setStreaming: (b) => set({ isStreaming: b }),
  setError: (msg) => set({ error: msg }),

  reset: () =>
    set({
      sessionId: null,
      messages: [],
      mountedComponents: new Map(),
      componentStates: new Map(),
      isStreaming: false,
      error: null,
      activeAssistantMessageId: null,
    }),
}));

/** Convenience id factory exported for hooks/components that need ids. */
export { uid as composeUid };
