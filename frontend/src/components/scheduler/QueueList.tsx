'use client';

import { QueueItem } from '@/components/scheduler/QueueItem';
import type { Post } from '@/hooks/use-posts';

interface QueueListProps {
  items: Post[];
  onEdit?: (post: Post) => void;
  onCancel?: (post: Post) => void;
}

/**
 * Ordered list of upcoming queued posts. Renders one `QueueItem` per row
 * (CLAUDE.md §6 scheduler/QueueList).
 */
export function QueueList({ items, onEdit, onCancel }: QueueListProps): JSX.Element {
  return (
    <ul className="flex flex-col gap-2">
      {items.map((p) => (
        <QueueItem key={p.id} post={p} onEdit={onEdit} onCancel={onCancel} />
      ))}
    </ul>
  );
}
