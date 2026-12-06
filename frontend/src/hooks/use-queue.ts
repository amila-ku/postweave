'use client';

import { useQuery } from '@tanstack/react-query';

import { api } from '@/lib/api';
import type { Post } from './use-posts';

/**
 * Upcoming queue feed. Returns the next N scheduled posts ordered by
 * `scheduled_at` ascending. Cache key includes `limit` so different page
 * sizes don't collide.
 */
export function useQueue(limit = 50) {
  return useQuery<Post[]>({
    queryKey: ['queue', limit],
    queryFn: async () =>
      api
        .get('posts/queue', { searchParams: { limit } })
        .json<{ data: Post[] } | Post[]>()
        .then((res) => (Array.isArray(res) ? res : res.data)),
  });
}
