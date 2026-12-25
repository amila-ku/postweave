'use client';

import { Radio } from 'lucide-react';

import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { formatChannelNames, useChannelNames } from '@/hooks/use-channels';
import { cn } from '@/lib/utils';
import type { Post } from '@/hooks/use-posts';
import type { Platform } from '@/types/platform';

interface CalendarPostPillProps {
  post: Post;
  onClick?: (post: Post) => void;
}

const PILL_STYLES: Record<Platform | 'multi', string> = {
  instagram: 'bg-pink-50 text-pink-800 border border-pink-200',
  facebook: 'bg-blue-50 text-blue-800 border border-blue-200',
  tiktok: 'bg-gray-100 text-gray-700 border border-gray-300',
  twitter: 'bg-sky-50 text-sky-800 border border-sky-200',
  multi: 'bg-brand-50 text-brand-800 border border-brand-200',
};

function inferKey(platforms: Platform[]): Platform | 'multi' {
  if (platforms.length > 1) return 'multi';
  return platforms[0] ?? 'multi';
}

/**
 * Calendar cell pill — platform-coloured per CLAUDE.md §17.9. Click opens the
 * `PostPreviewModal` via the parent calendar view.
 */
export function CalendarPostPill({
  post,
  onClick,
}: CalendarPostPillProps): JSX.Element {
  const key = inferKey(post.platforms);
  const channels = formatChannelNames(useChannelNames(post.target_channel_ids));
  const isMulti = key === 'multi';
  const singlePlatform = isMulti ? undefined : (key as Platform);
  const time = post.scheduled_at
    ? new Date(post.scheduled_at).toLocaleTimeString([], {
        hour: 'numeric',
        minute: '2-digit',
      })
    : '';

  return (
    <button
      type="button"
      onClick={() => onClick?.(post)}
      title={channels ? `${post.content}\n→ ${channels}` : post.content}
      className={cn(
        'flex w-full items-center gap-1 truncate rounded-md px-1.5 py-0.5 text-xs',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
        PILL_STYLES[key],
      )}
    >
      {isMulti ? (
        <Radio className="h-3 w-3 shrink-0" aria-hidden="true" />
      ) : singlePlatform ? (
        <PlatformIcon
          platform={singlePlatform}
          className="h-3 w-3"
          colored={false}
        />
      ) : null}
      <span className="truncate">
        {time ? <span className="mr-1 font-medium">{time}</span> : null}
        {post.content || 'Untitled post'}
      </span>
    </button>
  );
}
