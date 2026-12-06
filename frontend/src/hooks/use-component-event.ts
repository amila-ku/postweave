'use client';

import { useMutation } from '@tanstack/react-query';

import { api } from '@/lib/api';
import { useComposeStore } from '@/stores/compose-store';

/**
 * Posts a component event (user interaction on an AG-UI card) back to the
 * agent. The backend treats this as the start of a new turn and emits a fresh
 * SSE stream on the original /compose/stream connection of the next /send.
 *
 * `POST /api/v1/compose/event` returns 202 — fire and forget. We don't store
 * the response because all UI state changes come via the SSE stream.
 */
export interface ComponentEventInput {
  componentId: string;
  event: string;
  payload: unknown;
}

export function useComponentEvent() {
  return useMutation<void, Error, ComponentEventInput>({
    mutationFn: async ({ componentId, event, payload }) => {
      const sessionId = useComposeStore.getState().sessionId;
      if (!sessionId) {
        console.warn('[compose] component event fired without active session');
        return;
      }
      await api
        .post('compose/event', {
          json: {
            session_id: sessionId,
            component_id: componentId,
            event,
            payload,
          },
        })
        .json()
        .catch((err) => {
          console.warn('[compose] component event failed', err);
        });
    },
  });
}
