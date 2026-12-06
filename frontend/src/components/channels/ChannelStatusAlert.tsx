'use client';

import Link from 'next/link';
import { AlertTriangle } from 'lucide-react';

import { useChannels } from '@/hooks/use-channels';
import { cn } from '@/lib/utils';

interface ChannelStatusAlertProps {
  className?: string;
}

/**
 * Workspace-wide banner shown in `AppShell` when any channel is in
 * `NEEDS_RECONNECT` state. Silent if everything is healthy or while loading
 * (CLAUDE.md §6 channels/ChannelStatusAlert).
 */
export function ChannelStatusAlert({ className }: ChannelStatusAlertProps): JSX.Element | null {
  const { data, isLoading } = useChannels();
  if (isLoading || !data) return null;

  const needsReconnect = data.filter((c) => c.status === 'NEEDS_RECONNECT');
  if (needsReconnect.length === 0) return null;

  const channelCount = needsReconnect.length;
  const label =
    channelCount === 1
      ? `${needsReconnect[0]?.display_name ?? 'A channel'} needs to be reconnected.`
      : `${channelCount} channels need to be reconnected.`;

  return (
    <div
      role="alert"
      className={cn(
        'flex items-center justify-between gap-3 border-b border-amber-200 bg-amber-50 px-6 py-2 text-sm text-amber-700',
        className,
      )}
    >
      <div className="flex items-center gap-2">
        <AlertTriangle className="h-4 w-4" aria-hidden="true" />
        <span>{label}</span>
      </div>
      <Link
        href={'/channels' as never}
        className="font-medium text-amber-800 underline-offset-2 hover:underline"
      >
        Review channels
      </Link>
    </div>
  );
}
