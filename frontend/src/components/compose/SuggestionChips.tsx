'use client';

import { cn } from '@/lib/utils';

const SUGGESTIONS = [
  'Post to all my channels',
  'Schedule for next Tuesday morning',
  "Repost last week's top performer",
] as const;

interface SuggestionChipsProps {
  onPick: (text: string) => void;
  disabled?: boolean;
  className?: string;
}

/**
 * Empty-state quick-start chips shown above the input bar when the
 * conversation has no messages yet. Tapping a chip submits it as the user
 * message.
 */
export function SuggestionChips({
  onPick,
  disabled,
  className,
}: SuggestionChipsProps): JSX.Element {
  return (
    <div className={cn('flex flex-wrap justify-center gap-2', className)}>
      {SUGGESTIONS.map((text) => (
        <button
          key={text}
          type="button"
          disabled={disabled}
          onClick={() => onPick(text)}
          className={cn(
            'rounded-md border border-gray-200 bg-white px-3 py-1.5 text-sm text-gray-700 transition-colors',
            'hover:border-brand-200 hover:bg-brand-50 hover:text-brand-800',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
            'disabled:pointer-events-none disabled:opacity-50',
          )}
          data-testid="suggestion-chip"
        >
          {text}
        </button>
      ))}
    </div>
  );
}
