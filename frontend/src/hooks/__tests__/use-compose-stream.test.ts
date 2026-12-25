// Compose stream session handling: the server assigns session ids, and an
// expired session is replaced by a new one without bothering the user.
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useComposeStore } from '@/stores/compose-store';
import type { AgUiEvent } from '@/types/a2ui';

import { useComposeStream } from '../use-compose-stream';

vi.mock('@/lib/auth-tokens', () => ({
  getAccessToken: () => 'token',
  refreshAccessToken: async () => 'token',
}));

const sse = (events: AgUiEvent[]): Response =>
  new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(''), {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  });

const turn = (sessionId: string): AgUiEvent[] => [
  { type: 'RUN_STARTED', run_id: 'r1', session_id: sessionId },
  { type: 'TEXT_MESSAGE_CONTENT', delta: 'Hi!' },
  { type: 'RUN_FINISHED', run_id: 'r1', session_id: sessionId },
];

const sessionNotFound: AgUiEvent = {
  type: 'RUN_ERROR',
  message: 'Compose session not found',
  code: 'session_not_found',
};

let fetchMock: ReturnType<typeof vi.fn>;
const sentSessionIds = (): Array<string | null> =>
  fetchMock.mock.calls.map(
    ([, init]) => JSON.parse((init as RequestInit).body as string).session_id,
  );

beforeEach(() => {
  useComposeStore.getState().reset();
  useComposeStore.getState().startSession();
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('useComposeStream sessions', () => {
  it('sends no session id on the first turn and adopts the one the server assigns', async () => {
    fetchMock.mockResolvedValueOnce(sse(turn('srv-1'))).mockResolvedValueOnce(sse(turn('srv-1')));
    const { result } = renderHook(() => useComposeStream());

    await act(() => result.current.send('first'));
    expect(useComposeStore.getState().sessionId).toBe('srv-1');

    await act(() => result.current.send('second'));
    expect(sentSessionIds()).toEqual([null, 'srv-1']);
    expect(useComposeStore.getState().error).toBeNull();
  });

  it('resends as a new session when the server no longer has ours', async () => {
    useComposeStore.getState().setSessionId('expired');
    fetchMock
      .mockResolvedValueOnce(sse([sessionNotFound]))
      .mockResolvedValueOnce(sse(turn('srv-2')));
    const { result } = renderHook(() => useComposeStream());

    await act(() => result.current.send('hello again'));

    expect(sentSessionIds()).toEqual(['expired', null]);
    expect(useComposeStore.getState().sessionId).toBe('srv-2');
    expect(useComposeStore.getState().error).toBeNull();
    const messages = useComposeStore.getState().messages;
    expect(messages.filter((m) => m.role === 'user').map((m) => m.content)).toEqual([
      'hello again',
    ]);
    expect(messages.at(-1)?.content).toBe('Hi!');
  });

  it('shows an error instead of looping if a new session is also not found', async () => {
    useComposeStore.getState().setSessionId('expired');
    fetchMock.mockImplementation(async () => sse([sessionNotFound]));
    const { result } = renderHook(() => useComposeStream());

    await act(() => result.current.send('hello'));

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(useComposeStore.getState().error).toMatch('Compose session not found');
    expect(useComposeStore.getState().isStreaming).toBe(false);
  });
});

/** A 200 stream that sends `events`, then drops the connection on the next read. */
const droppedStream = (events: AgUiEvent[]): Response => {
  const encoder = new TextEncoder();
  let sent = false;
  return new Response(
    new ReadableStream({
      pull(controller) {
        if (sent) {
          controller.error(new TypeError('network connection lost'));
          return;
        }
        sent = true;
        controller.enqueue(
          encoder.encode(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')),
        );
      },
    }),
    { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
  );
};

describe('useComposeStream retries', () => {
  it('resends a turn whose request never reached the server', async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(sse(turn('srv-3')));
    const { result } = renderHook(() => useComposeStream());

    await act(() => result.current.send('hello'));

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(sentSessionIds()).toEqual([null, null]);
    expect(useComposeStore.getState().sessionId).toBe('srv-3');
    expect(useComposeStore.getState().error).toBeNull();
  });

  it('does not resend once the server has started the turn', async () => {
    fetchMock.mockResolvedValueOnce(
      droppedStream([{ type: 'RUN_STARTED', run_id: 'r1', session_id: 'srv-4' }]),
    );
    const { result } = renderHook(() => useComposeStream());

    await act(() => result.current.send('schedule it'));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(useComposeStore.getState().sessionId).toBe('srv-4');
    expect(useComposeStore.getState().error).toMatch('Connection lost');
    expect(useComposeStore.getState().isStreaming).toBe(false);
  });
});
