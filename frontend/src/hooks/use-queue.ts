'use client';

import { useQuery } from '@tanstack/react-query';

import { fetchQueue, type Post } from './use-posts';

/**
 * Upcoming queue feed. Returns the next N scheduled posts ordered by
 * `scheduled_at` ascending. Cache key includes `limit` so different page
 * sizes don't collide. `GET /posts/queue` returns `{ items }`, mapped to
 * `Post` by fetchQueue.
 */
export function useQueue(limit = 50) {
  return useQuery<Post[]>({
    queryKey: ['queue', limit],
    queryFn: () => fetchQueue(limit),
  });
}
