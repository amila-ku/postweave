'use client';

import { format } from 'date-fns';
import { Pencil, Trash2 } from 'lucide-react';

import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { PostStatusBadge } from '@/components/posts/PostStatusBadge';
import { Button } from '@/components/ui/button';
import type { Post } from '@/hooks/use-posts';
import { cn } from '@/lib/utils';

interface QueueItemProps {
  post: Post;
  onEdit?: (post: Post) => void;
  onCancel?: (post: Post) => void;
  className?: string;
}

/**
 * Single row in the upcoming queue: scheduled time · platform dots ·
 * 1-line content preview · status · edit / cancel actions
 * (CLAUDE.md §6 scheduler/QueueItem).
 */
export function QueueItem({ post, onEdit, onCancel, className }: QueueItemProps): JSX.Element {
  const date = post.scheduled_at ? new Date(post.scheduled_at) : null;

  return (
    <li
      className={cn(
        'flex items-center gap-3 rounded-lg border border-border bg-background px-4 py-3',
        className,
      )}
    >
      <div className="w-24 shrink-0 text-xs text-muted-foreground">
        {date ? (
          <>
            <div className="font-medium text-foreground">
              {format(date, 'MMM d')}
            </div>
            <div>{format(date, 'h:mm a')}</div>
          </>
        ) : (
          <span>Unscheduled</span>
        )}
      </div>

      <div className="flex w-16 shrink-0 items-center gap-1">
        {post.platforms.map((p) => (
          <PlatformIcon key={p} platform={p} className="h-4 w-4" />
        ))}
      </div>

      <p className="min-w-0 flex-1 truncate text-sm text-foreground">
        {post.content || 'Untitled post'}
      </p>

      <PostStatusBadge status={post.status} />

      <div className="flex shrink-0 items-center gap-1">
        {onEdit ? (
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Edit post ${post.id}`}
            onClick={() => onEdit(post)}
          >
            <Pencil className="h-4 w-4" aria-hidden="true" />
          </Button>
        ) : null}
        {onCancel ? (
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Cancel post ${post.id}`}
            onClick={() => onCancel(post)}
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </Button>
        ) : null}
      </div>
    </li>
  );
}
