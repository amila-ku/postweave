'use client';

import { useEffect, useState } from 'react';
import { z } from 'zod';

import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { cn } from '@/lib/utils';
import {
  PLATFORM_LABELS,
  PLATFORMS,
  type Platform,
} from '@/types/platform';
import type { AgUiCardEventHandler } from '../events/agui-event-types';

export const PlatformPickerPropsSchema = z.object({
  available: z.array(z.enum(PLATFORMS)).default([...PLATFORMS]),
  selected: z.array(z.enum(PLATFORMS)).default([]),
});

export type PlatformPickerProps = z.infer<typeof PlatformPickerPropsSchema> & {
  onEvent?: AgUiCardEventHandler;
};

/**
 * Multi-select platform chips. Emits `platform_selected` with the new
 * selection on every toggle.
 *
 * Pure card — never fetches data, props arrive from the agent.
 */
export function PlatformPicker({
  available,
  selected,
  onEvent,
}: PlatformPickerProps): JSX.Element {
  const [local, setLocal] = useState<Platform[]>(selected);

  // If the agent pushes a new STATE_SNAPSHOT/DELTA, props.selected changes —
  // sync local state so external updates are reflected. We compare by joined
  // key to avoid resetting on identical-content array re-renders.
  const selectedKey = selected.join(',');
  const localKey = local.join(',');
  useEffect(() => {
    if (selectedKey !== localKey) setLocal(selected);
  }, [selectedKey, localKey, selected]);

  function toggle(platform: Platform): void {
    const next = local.includes(platform)
      ? local.filter((p) => p !== platform)
      : [...local, platform];
    setLocal(next);
    onEvent?.('platform_selected', { platforms: next });
  }

  return (
    <div
      className="space-y-2"
      role="group"
      aria-label="Select channels for this post"
    >
      <p className="text-xs text-muted-foreground">Pick the channels:</p>
      <div className="flex flex-wrap gap-2">
        {available.map((platform) => {
          const active = local.includes(platform);
          return (
            <button
              key={platform}
              type="button"
              role="checkbox"
              aria-checked={active}
              aria-label={`${PLATFORM_LABELS[platform]}${active ? ' selected' : ''}`}
              onClick={() => toggle(platform)}
              className={cn(
                'inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-sm transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
                active
                  ? 'border-brand-400 bg-brand-50 text-brand-800'
                  : 'border-gray-200 bg-white text-gray-700 hover:border-brand-200 hover:bg-brand-50/40',
              )}
            >
              <PlatformIcon platform={platform} className="h-4 w-4" />
              <span>{PLATFORM_LABELS[platform]}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
