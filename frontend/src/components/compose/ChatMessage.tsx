'use client';

import { cn } from '@/lib/utils';
import type { ChatMessage as ChatMessageType } from '@/types/a2ui';

import { AgUiRenderer } from '@/components/agui/AgUiRenderer';

interface ChatMessageProps {
  message: ChatMessageType;
}

/**
 * Single chat bubble. AG-UI cards (if any) render below the bubble.
 *
 * Bubble styles match CLAUDE.md §17.8 exactly:
 *   - AI:   bg-gray-100 text-gray-900 rounded-lg rounded-tl-sm max-w-sm
 *   - User: bg-brand-400 text-white rounded-lg rounded-tr-sm max-w-sm
 */
export function ChatMessage({ message }: ChatMessageProps): JSX.Element {
  const isUser = message.role === 'user';
  const componentIds = message.componentIds ?? [];

  return (
    <div
      className={cn(
        'flex w-full animate-fade-in flex-col gap-1',
        isUser ? 'items-end' : 'items-start',
      )}
      data-testid={isUser ? 'chat-message-user' : 'chat-message-assistant'}
    >
      {message.content ? (
        <div
          className={cn(
            'max-w-sm whitespace-pre-wrap rounded-lg px-3 py-2 text-sm',
            isUser
              ? 'rounded-tr-sm bg-brand-400 text-white'
              : 'rounded-tl-sm bg-gray-100 text-gray-900',
          )}
          role={message.role === 'system' ? 'status' : undefined}
        >
          {message.content}
        </div>
      ) : null}

      {!isUser && componentIds.length > 0 ? (
        <AgUiRenderer componentIds={componentIds} />
      ) : null}
    </div>
  );
}
