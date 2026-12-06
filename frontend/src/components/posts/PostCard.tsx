import { format } from 'date-fns';

import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { PostStatusBadge } from '@/components/posts/PostStatusBadge';
import { cn } from '@/lib/utils';
import type { Post } from '@/hooks/use-posts';

interface PostCardProps {
  post: Post;
  onClick?: (post: Post) => void;
  className?: string;
}

/**
 * Compact post summary card used in lists (calendar drawers, queue spillover).
 */
export function PostCard({ post, onClick, className }: PostCardProps): JSX.Element {
  const scheduledLabel = post.scheduled_at
    ? format(new Date(post.scheduled_at), "EEE d MMM, h:mm a")
    : 'Draft — not scheduled';

  return (
    <button
      type="button"
      onClick={() => onClick?.(post)}
      className={cn(
        'flex w-full flex-col gap-2 rounded-lg border border-border bg-background p-4 text-left transition-colors',
        'hover:border-brand-200 hover:bg-brand-50/40',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          {post.platforms.map((p) => (
            <PlatformIcon key={p} platform={p} className="h-4 w-4" />
          ))}
        </div>
        <PostStatusBadge status={post.status} />
      </div>
      <p className="line-clamp-2 text-sm text-foreground">
        {post.content || 'Untitled post'}
      </p>
      <p className="text-xs text-muted-foreground">{scheduledLabel}</p>
    </button>
  );
}
