'use client';

import { Clock } from 'lucide-react';

import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';

interface TimeSlotPickerProps {
  /** ISO local string suitable for `<input type="datetime-local">`. */
  value: string;
  onChange: (value: string) => void;
  /** IANA timezone identifier — display only. */
  timezone?: string;
  disabled?: boolean;
  label?: string;
  className?: string;
}

/**
 * `<input type="datetime-local">` wrapper that displays the user's IANA
 * timezone alongside the field (CLAUDE.md §6 scheduler/TimeSlotPicker,
 * ADR-008).
 */
export function TimeSlotPicker({
  value,
  onChange,
  timezone,
  disabled,
  label = 'Schedule time',
  className,
}: TimeSlotPickerProps): JSX.Element {
  return (
    <div className={cn('flex flex-col gap-1', className)}>
      <label className="text-sm font-medium text-foreground" htmlFor="time-slot">
        {label}
      </label>
      <div className="flex items-center gap-2">
        <Input
          id="time-slot"
          type="datetime-local"
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className="max-w-xs"
        />
        {timezone ? (
          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
            <Clock className="h-3 w-3" aria-hidden="true" />
            {timezone}
          </span>
        ) : null}
      </div>
    </div>
  );
}
