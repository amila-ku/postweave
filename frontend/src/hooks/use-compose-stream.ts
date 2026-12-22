'use client';

import { useCallback, useEffect, useRef } from 'react';

import { parseSseChunk } from '@/lib/agui-renderer';
import { getAccessToken, refreshAccessToken } from '@/lib/auth-tokens';
import { composeUid, useComposeStore } from '@/stores/compose-store';
import type { AgUiEvent, ChatMessage } from '@/types/a2ui';

/**
 * Opens an SSE-style POST stream against `/api/v1/compose/stream` and pipes
 * AG-UI events into the compose store (CLAUDE.md §16.7).
 *
 * Browser `EventSource` doesn't support POST or custom headers, so we use
 * `fetch()` + a `ReadableStream` reader and parse SSE wire format manually.
 *
 * Reconnect strategy:
 *   100ms → 200ms → 400ms → bail with RUN_ERROR + re-enable input.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const STREAM_PATH = '/api/v1/compose/stream';
const BACKOFF_MS = [100, 200, 400] as const;

export interface UseComposeStream {
  send: (message: string) => Promise<void>;
  isStreaming: boolean;
  error: string | null;
  retry: () => void;
}

interface PendingTurn {
  message: string;
  sessionId: string | null;
}

export function useComposeStream(): UseComposeStream {
  const isStreaming = useComposeStore((s) => s.isStreaming);
  const error = useComposeStore((s) => s.error);
  const abortRef = useRef<AbortController | null>(null);
  const lastTurnRef = useRef<PendingTurn | null>(null);

  // Abort any in-flight stream on unmount.
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const dispatch = useCallback((event: AgUiEvent) => {
    const s = useComposeStore.getState();
    switch (event.type) {
      case 'RUN_STARTED': {
        const id = composeUid('msg');
        const assistant: ChatMessage = {
          id,
          role: 'assistant',
          content: '',
          createdAt: new Date().toISOString(),
          componentIds: [],
        };
        s.appendMessage(assistant);
        s.setActiveAssistantMessage(id);
        s.setStreaming(true);
        s.setError(null);
        break;
      }
      case 'TEXT_MESSAGE_CONTENT': {
        const target = event.message_id ?? s.activeAssistantMessageId;
        if (!target) {
          const id = composeUid('msg');
          s.appendMessage({
            id,
            role: 'assistant',
            content: event.delta,
            createdAt: new Date().toISOString(),
            componentIds: [],
          });
          s.setActiveAssistantMessage(id);
        } else {
          s.appendDelta(target, event.delta);
        }
        break;
      }
      case 'TOOL_CALL_START': {
        for (const comp of event.payload.components) {
          s.mountComponent(comp);
        }
        break;
      }
      case 'TOOL_CALL_END':
        // Component already live — no-op.
        break;
      case 'STATE_SNAPSHOT':
        s.applyStateSnapshot(event.component_id, event.props);
        break;
      case 'STATE_DELTA':
        s.applyStateDelta(event.component_id, event.patch);
        break;
      case 'RUN_FINISHED':
        s.setStreaming(false);
        s.setActiveAssistantMessage(null);
        break;
      case 'RUN_ERROR':
        s.setStreaming(false);
        s.setActiveAssistantMessage(null);
        s.setError(event.detail ? `${event.message}: ${event.detail}` : event.message);
        break;
      default:
        break;
    }
  }, []);

  /**
   * Open one stream attempt. Returns true on graceful completion (RUN_FINISHED
   * or stream end), false on a network/IO failure that should trigger backoff.
   */
  const openStream = useCallback(
    async (turn: PendingTurn, signal: AbortSignal): Promise<boolean> => {
      const send = (token: string | null): Promise<Response> =>
        fetch(`${API_URL}${STREAM_PATH}`, {
          method: 'POST',
          signal,
          headers: {
            'Content-Type': 'application/json',
            Accept: 'text/event-stream',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify({
            message: turn.message,
            session_id: turn.sessionId,
            session_state: {},
          }),
        });
      let response: Response;
      try {
        const token = getAccessToken() ?? (await refreshAccessToken(null));
        response = await send(token);
        if (response.status === 401 && token) {
          // Access token expired: refresh once and resend.
          const fresh = await refreshAccessToken(token);
          if (fresh) response = await send(fresh);
        }
      } catch (err) {
        if ((err as { name?: string }).name === 'AbortError') return true;
        console.warn('[compose-stream] fetch failed', err);
        return false;
      }

      if (!response.ok || !response.body) {
        console.warn('[compose-stream] non-OK response', response.status);
        return false;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      try {
        while (!signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const { events, remainder } = parseSseChunk(buffer);
          buffer = remainder;
          for (const event of events) {
            dispatch(event);
          }
        }
        // Drain any trailing data.
        buffer += decoder.decode();
        const { events } = parseSseChunk(buffer + '\n\n');
        for (const event of events) dispatch(event);
        return true;
      } catch (err) {
        if ((err as { name?: string }).name === 'AbortError') return true;
        console.warn('[compose-stream] read error', err);
        return false;
      } finally {
        try {
          reader.releaseLock();
        } catch {
          /* ignore */
        }
      }
    },
    [dispatch],
  );

  const runWithBackoff = useCallback(
    async (turn: PendingTurn) => {
      const controller = new AbortController();
      abortRef.current?.abort();
      abortRef.current = controller;

      for (let attempt = 0; attempt <= BACKOFF_MS.length; attempt++) {
        if (controller.signal.aborted) return;
        const ok = await openStream(turn, controller.signal);
        if (ok) return;
        if (attempt < BACKOFF_MS.length) {
          const delay = BACKOFF_MS[attempt] ?? 400;
          await new Promise((res) => setTimeout(res, delay));
          continue;
        }
        // Exhausted — surface RUN_ERROR and re-enable input.
        dispatch({
          type: 'RUN_ERROR',
          message: 'Compose stream disconnected',
          detail: 'Unable to reconnect after 3 attempts. Please try again.',
        });
      }
    },
    [dispatch, openStream],
  );

  const send = useCallback(
    async (message: string) => {
      const trimmed = message.trim();
      if (!trimmed) return;
      const s = useComposeStore.getState();
      if (!s.sessionId) s.startSession();
      const sessionId = useComposeStore.getState().sessionId;

      // Optimistically render user bubble.
      const userMessage: ChatMessage = {
        id: composeUid('msg'),
        role: 'user',
        content: trimmed,
        createdAt: new Date().toISOString(),
      };
      useComposeStore.getState().appendMessage(userMessage);
      useComposeStore.getState().setError(null);

      const turn: PendingTurn = { message: trimmed, sessionId };
      lastTurnRef.current = turn;
      await runWithBackoff(turn);
    },
    [runWithBackoff],
  );

  const retry = useCallback(() => {
    const last = lastTurnRef.current;
    if (!last) return;
    void runWithBackoff(last);
  }, [runWithBackoff]);

  return {
    send,
    isStreaming,
    error,
    retry,
  };
}
