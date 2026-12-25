'use client';

import { format } from 'date-fns';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { PostStatusBadge } from '@/components/posts/PostStatusBadge';
import { PlatformContentVariant } from '@/components/posts/PlatformContentVariant';
import { formatChannelNames, useChannelNames } from '@/hooks/use-channels';
import type { Post } from '@/hooks/use-posts';

interface PostPreviewModalProps {
  post: Post | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCancel?: (post: Post) => void;
}

/**
 * Full post detail drawer — surfaces per-platform variants, status, and
 * scheduled time and target channels. The cancel callback is wired by the host page
 * (CLAUDE.md §6 posts/PostPreviewModal).
 */
export function PostPreviewModal({
  post,
  open,
  onOpenChange,
  onCancel,
}: PostPreviewModalProps): JSX.Element | null {
  // Hooks run before the early return so their order never changes.
  const channels = formatChannelNames(
    useChannelNames(post?.target_channel_ids),
  );
  if (!post) return null;

  const scheduledLabel = post.scheduled_at
    ? format(new Date(post.scheduled_at), "EEE d MMM 'at' h:mm a")
    : 'Not scheduled';

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>Post preview</DialogTitle>
          <DialogDescription className="flex items-center gap-2">
            <PostStatusBadge status={post.status} />
            <span>{scheduledLabel}</span>
          </DialogDescription>
          {channels ? (
            <p className="text-sm text-muted-foreground">
              Publishing to {channels}
            </p>
          ) : null}
        </DialogHeader>

        <div className="flex max-h-96 flex-col gap-3 overflow-y-auto">
          {post.variants.length > 0 ? (
            post.variants.map((v) => (
              <PlatformContentVariant
                key={v.platform}
                platform={v.platform}
                content={v.content}
              />
            ))
          ) : (
            <p className="rounded-md border border-border bg-background p-3 text-sm text-muted-foreground">
              {post.content || 'No content yet.'}
            </p>
          )}
        </div>

        <DialogFooter>
          {onCancel ? (
            <Button variant="outline" onClick={() => onCancel(post)}>
              Cancel post
            </Button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
