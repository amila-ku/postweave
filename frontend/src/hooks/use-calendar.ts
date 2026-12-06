'use client';

import { useQuery } from '@tanstack/react-query';

import { api } from '@/lib/api';
import type { Post } from './use-posts';

/**
 * Calendar feed hook. Returns posts whose `scheduled_at` falls between
 * [start, end). The page passes ISO8601 strings — the query key uses them
 * verbatim for cache stability.
 */
export function useCalendar(start: string, end: string) {
  return useQuery<Post[]>({
    queryKey: ['calendar', start, end],
    enabled: Boolean(start && end),
    queryFn: async () =>
      api
        .get('posts/calendar', { searchParams: { start, end } })
        .json<{ data: Post[] } | Post[]>()
        .then((res) => (Array.isArray(res) ? res : res.data)),
  });
}
