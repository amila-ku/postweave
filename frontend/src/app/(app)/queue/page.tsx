'use client';

import Link from 'next/link';
import { ListOrdered } from 'lucide-react';

import { PageHeader } from '@/components/layout/PageHeader';
import { QueueList } from '@/components/scheduler/QueueList';
import { EmptyState } from '@/components/shared/EmptyState';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useDeletePost, type Post } from '@/hooks/use-posts';
import { useQueue } from '@/hooks/use-queue';
import { useRouter } from 'next/navigation';

/**
 * Upcoming post queue. Shows next 50 scheduled posts; skeleton while loading
 * and `EmptyState` when empty (CLAUDE.md §18.2, §18.3).
 */
export default function QueuePage(): JSX.Element {
  const router = useRouter();
  const { data, isLoading } = useQueue(50);
  const deletePost = useDeletePost();

  const handleEdit = (post: Post): void => {
    router.push(`/compose?post=${post.id}`);
  };

  const handleCancel = (post: Post): void => {
    deletePost.mutate(post.id);
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Queue"
        description="The next 50 posts scheduled to publish."
      />

      {isLoading ? (
        <ul className="flex flex-col gap-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <li key={i}>
              <Skeleton className="h-16 w-full" />
            </li>
          ))}
        </ul>
      ) : !data || data.length === 0 ? (
        <EmptyState
          icon={<ListOrdered className="h-8 w-8" aria-hidden="true" />}
          title="Your queue is empty"
          description="Schedule a post and it will appear here, sorted by send time."
          cta={
            <Button asChild>
              <Link href={'/compose' as never}>Schedule a post</Link>
            </Button>
          }
        />
      ) : (
        <QueueList items={data} onEdit={handleEdit} onCancel={handleCancel} />
      )}
    </div>
  );
}
