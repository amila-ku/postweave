'use client';

import { format } from 'date-fns';
import { z } from 'zod';

import { cn } from '@/lib/utils';
import type { AgUiCardEventHandler } from '../events/agui-event-types';

const TimeSlotSchema = z.object({
  label: z.string(),
  iso: z.string(),
  engagement_score: z.number().min(0).max(1).default(0),
});

export const TimeSlotSuggestionPropsSchema = z.object({
  slots: z.array(TimeSlotSchema).default([]),
});

export type TimeSlotSuggestionProps = z.infer<typeof TimeSlotSuggestionPropsSchema> & {
  onEvent?: AgUiCardEventHandler;
};

function safeFormat(iso: string): string {
  try {
    return format(new Date(iso), 'EEE d MMM, h:mm a');
  } catch {
    return iso;
  }
}

/**
 * AI-recommended posting slots. Each row shows the time + a tiny engagement
 * bar. Clicking a slot emits `time_slot_selected` with the ISO timestamp.
 */
export function TimeSlotSuggestion({
  slots,
  onEvent,
}: TimeSlotSuggestionProps): JSX.Element {
  if (slots.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">No suggested slots available.</p>
    );
  }

  return (
    <ul className="space-y-2" aria-label="Suggested time slots">
      {slots.map((slot) => {
        const pct = Math.round(slot.engagement_score * 100);
        return (
          <li key={slot.iso}>
            <button
              type="button"
              onClick={() => onEvent?.('time_slot_selected', { iso: slot.iso })}
              className={cn(
                'flex w-full items-center justify-between gap-3 rounded-md border border-gray-200 bg-white p-2.5 text-left transition-colors',
                'hover:border-brand-200 hover:bg-brand-50/40',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
              )}
              aria-label={`Pick ${slot.label || safeFormat(slot.iso)} — engagement ${pct}%`}
            >
              <div className="flex flex-col">
                <span className="text-sm text-gray-900">
                  {slot.label || safeFormat(slot.iso)}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {safeFormat(slot.iso)}
                </span>
              </div>
              <div className="flex w-24 flex-col items-end gap-1">
                <span className="font-mono text-xs text-muted-foreground">
                  {pct}%
                </span>
                <div className="h-1.5 w-full rounded-full bg-gray-100" aria-hidden="true">
                  <div
                    className="h-1.5 rounded-full bg-brand-400"
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
