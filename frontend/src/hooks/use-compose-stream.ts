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
 *   Only requests that never reached the server are resent (the fetch failed,
 *   or a non-2xx response). Once a 200 stream has started the server is
 *   working on the turn, so a dropped stream is reported, not resent: a resend
 *   could run the turn twice (e.g. schedule a post twice).
 *
 * Sessions: each request sends the store's current `sessionId` (null for a
 * new conversation) and adopts the id the server returns on `RUN_STARTED`.
 * If the server no longer has the session (24h TTL), the turn is resent once
 * as a new session.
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
}

/** Outcome of one stream attempt. */
type StreamResult = 'done' | 'failed' | 'interrupted' | 'session-not-found';

const SESSION_NOT_FOUND = 'session_not_found';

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
        if (event.session_id) s.setSessionId(event.session_id);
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
   * Open one stream attempt. Returns 'done' on graceful completion
   * (RUN_FINISHED or stream end), 'failed' when the request never reached
   * the server (safe to resend), 'interrupted' when the stream dropped after
   * the server started the turn (not safe to resend), and 'session-not-found'
   * when the server no longer has the session we sent (not shown to the user).
   */
  const openStream = useCallback(
    async (turn: PendingTurn, signal: AbortSignal): Promise<StreamResult> => {
      const sessionId = useComposeStore.getState().sessionId;
      let sessionNotFound = false;
      const handle = (event: AgUiEvent): void => {
        if (event.type === 'RUN_ERROR' && event.code === SESSION_NOT_FOUND && sessionId) {
          sessionNotFound = true;
          return;
        }
        dispatch(event);
      };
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
            session_id: sessionId,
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
        if ((err as { name?: string }).name === 'AbortError') return 'done';
        console.warn('[compose-stream] fetch failed', err);
        return 'failed';
      }

      if (!response.ok || !response.body) {
        console.warn('[compose-stream] non-OK response', response.status);
        return 'failed';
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
            handle(event);
          }
        }
        // Drain any trailing data.
        buffer += decoder.decode();
        const { events } = parseSseChunk(buffer + '\n\n');
        for (const event of events) handle(event);
        return sessionNotFound ? 'session-not-found' : 'done';
      } catch (err) {
        if ((err as { name?: string }).name === 'AbortError') return 'done';
        console.warn('[compose-stream] read error', err);
        return 'interrupted';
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

      let restartedSession = false;
      for (let attempt = 0; attempt <= BACKOFF_MS.length; attempt++) {
        if (controller.signal.aborted) return;
        const result = await openStream(turn, controller.signal);
        if (result === 'session-not-found' && !restartedSession) {
          // The server dropped our session (expired): resend as a new one.
          // Not a network failure, so it doesn't use up a backoff attempt.
          restartedSession = true;
          useComposeStore.getState().setSessionId(null);
          attempt--;
          continue;
        }
        if (result === 'session-not-found') {
          dispatch({
            type: 'RUN_ERROR',
            message: 'Compose session not found',
            detail: 'Please start over.',
          });
          return;
        }
        if (result === 'done') return;
        if (result === 'interrupted') {
          dispatch({
            type: 'RUN_ERROR',
            message: 'Connection lost',
            detail:
              'The reply was interrupted, and your message may already have been handled. Check before sending it again.',
          });
          return;
        }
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
      // Optimistically render user bubble.
      const userMessage: ChatMessage = {
        id: composeUid('msg'),
        role: 'user',
        content: trimmed,
        createdAt: new Date().toISOString(),
      };
      useComposeStore.getState().appendMessage(userMessage);
      useComposeStore.getState().setError(null);

      const turn: PendingTurn = { message: trimmed };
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
