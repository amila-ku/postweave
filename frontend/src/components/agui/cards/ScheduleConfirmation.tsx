'use client';

import { useQueryClient } from '@tanstack/react-query';
import { format } from 'date-fns';
import { CalendarClock, CheckCircle2 } from 'lucide-react';
import { useEffect } from 'react';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { PlatformIcon } from '@/components/shared/PlatformIcon';
import {
  PLATFORM_LABELS,
  PLATFORMS,
  type Platform,
} from '@/types/platform';
import type { AgUiCardEventHandler } from '../events/agui-event-types';

export const ScheduleConfirmationPropsSchema = z.object({
  post_id: z.string(),
  scheduled_at: z.string(),
  platforms: z.array(z.enum(PLATFORMS)).default([]),
});

export type ScheduleConfirmationProps = z.infer<typeof ScheduleConfirmationPropsSchema> & {
  onEvent?: AgUiCardEventHandler;
};

function safeFormat(iso: string): string {
  try {
    return format(new Date(iso), 'EEE d MMM yyyy, h:mm a');
  } catch {
    return iso;
  }
}

/**
 * Success card emitted after `schedule_post` resolves on the backend.
 *
 * Invalidates the calendar + queue caches on mount so the new post appears
 * everywhere immediately (CLAUDE.md §6.2 calendar cache rule).
 */
export function ScheduleConfirmation({
  post_id,
  scheduled_at,
  platforms,
  onEvent,
}: ScheduleConfirmationProps): JSX.Element {
  const queryClient = useQueryClient();

  useEffect(() => {
    void queryClient.invalidateQueries({ queryKey: ['calendar'] });
    void queryClient.invalidateQueries({ queryKey: ['queue'] });
  }, [queryClient, post_id]);

  function emit(action: 'edit' | 'reschedule' | 'cancel'): void {
    onEvent?.('confirmation_action', { post_id, action });
  }

  return (
    <div className="space-y-3" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-sm font-medium text-green-700">
        <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
        <span>Scheduled</span>
      </div>

      <div className="flex items-center gap-2 text-sm text-gray-900">
        <CalendarClock className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        <span>{safeFormat(scheduled_at)}</span>
      </div>

      <ul className="flex flex-wrap gap-1.5" aria-label="Posting to">
        {platforms.map((p: Platform) => (
          <li
            key={p}
            className="inline-flex items-center gap-1 rounded-md border border-gray-200 bg-white px-2 py-0.5 text-xs text-gray-700"
          >
            <PlatformIcon platform={p} className="h-3.5 w-3.5" />
            <span>{PLATFORM_LABELS[p]}</span>
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap gap-2 pt-1">
        <Button size="sm" variant="outline" onClick={() => emit('edit')}>
          Edit
        </Button>
        <Button size="sm" variant="outline" onClick={() => emit('reschedule')}>
          Reschedule
        </Button>
        <Button size="sm" variant="ghost" onClick={() => emit('cancel')}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
