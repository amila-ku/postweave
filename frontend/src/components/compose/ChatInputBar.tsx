'use client';

import { Paperclip, Send } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

interface ChatInputBarProps {
  onSend: (text: string) => void | Promise<void>;
  disabled?: boolean;
}

const MAX_TEXTAREA_HEIGHT = 180;

/**
 * Sticky chat input. Auto-resizes up to ~6 lines. Enter sends; Shift+Enter
 * inserts a newline. The attach button is a placeholder for the future
 * MediaPicker quick-shortcut.
 */
export function ChatInputBar({ onSend, disabled }: ChatInputBarProps): JSX.Element {
  const [value, setValue] = useState('');
  const ref = useRef<HTMLTextAreaElement>(null);

  // Auto-resize.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`;
  }, [value]);

  const submit = useCallback(async () => {
    const trimmed = value.trim();
    if (!trimmed || disabled) return;
    setValue('');
    await onSend(trimmed);
  }, [disabled, onSend, value]);

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
      className="sticky bottom-0 border-t border-gray-200 bg-background px-4 py-3"
      aria-label="Compose message"
    >
      <div className="mx-auto flex max-w-2xl items-end gap-2">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Attach media (coming soon)"
          disabled
          className="shrink-0"
        >
          <Paperclip className="h-4 w-4" aria-hidden="true" />
        </Button>

        <textarea
          ref={ref}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void submit();
            }
          }}
          disabled={disabled}
          rows={1}
          placeholder={disabled ? 'Waiting for response…' : 'Tell the agent what to post…'}
          aria-label="Message to the compose agent"
          data-testid="chat-input"
          className={cn(
            'flex-1 resize-none rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm transition-colors',
            'placeholder:text-muted-foreground',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
            'disabled:cursor-not-allowed disabled:opacity-50',
          )}
        />

        <Button
          type="submit"
          size="icon"
          aria-label="Send message"
          disabled={disabled || !value.trim()}
          data-testid="chat-send"
          className="shrink-0"
        >
          <Send className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </form>
  );
}
