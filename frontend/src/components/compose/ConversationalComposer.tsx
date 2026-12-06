'use client';

import { AlertCircle } from 'lucide-react';
import { useEffect, useRef } from 'react';

import { EmptyState } from '@/components/shared/EmptyState';
import { useComposeStream } from '@/hooks/use-compose-stream';
import { useComposeStore } from '@/stores/compose-store';
import { cn } from '@/lib/utils';

import { ChatInputBar } from './ChatInputBar';
import { ChatMessage } from './ChatMessage';
import { SuggestionChips } from './SuggestionChips';

/**
 * Conversational composer shell (CLAUDE.md §16).
 *
 * Responsibilities:
 *   - subscribe to compose-store messages,
 *   - drive the SSE stream via `useComposeStream`,
 *   - show typing indicator while `isStreaming`,
 *   - surface error bubble + retry on `RUN_ERROR`,
 *   - auto-scroll to newest message.
 */
export function ConversationalComposer(): JSX.Element {
  const messages = useComposeStore((s) => s.messages);
  const isStreaming = useComposeStore((s) => s.isStreaming);
  const error = useComposeStore((s) => s.error);
  const { send, retry } = useComposeStream();

  const scrollerRef = useRef<HTMLDivElement>(null);

  // Auto-scroll on new messages / streaming text.
  useEffect(() => {
    const el = scrollerRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, isStreaming]);

  const isEmpty = messages.length === 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        ref={scrollerRef}
        className="flex-1 overflow-y-auto px-4 py-6"
        role="log"
        aria-live="polite"
        aria-relevant="additions text"
        data-testid="chat-log"
      >
        <div className="mx-auto flex max-w-2xl flex-col gap-4">
          {isEmpty ? (
            <div className="space-y-6 py-12">
              <EmptyState
                title="What would you like to post today?"
                description="Tell the agent what you want to say, and which channels to share it on."
              />
              <SuggestionChips
                onPick={(text) => {
                  void send(text);
                }}
                disabled={isStreaming}
              />
            </div>
          ) : (
            messages.map((m) => <ChatMessage key={m.id} message={m} />)
          )}

          {isStreaming ? <TypingIndicator /> : null}

          {error ? (
            <div
              className={cn(
                'flex max-w-sm items-start gap-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700',
              )}
              role="alert"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div className="flex-1 space-y-1">
                <p>{error}</p>
                <button
                  type="button"
                  onClick={retry}
                  className="text-xs font-medium text-red-800 underline-offset-2 hover:underline"
                >
                  Retry
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>

      <ChatInputBar onSend={send} disabled={isStreaming} />
    </div>
  );
}

function TypingIndicator(): JSX.Element {
  return (
    <div
      className="flex items-center gap-1 rounded-lg rounded-tl-sm bg-gray-100 px-3 py-2"
      aria-label="Agent is typing"
      data-testid="typing-indicator"
    >
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-gray-500" />
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-gray-500 [animation-delay:150ms]" />
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-gray-500 [animation-delay:300ms]" />
    </div>
  );
}
