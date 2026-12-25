'use client';

import { useQuery } from '@tanstack/react-query';

import { fetchCalendar, type Post } from './use-posts';

/**
 * Calendar feed hook. Returns posts whose `scheduled_at` falls between
 * [start, end). The page passes ISO8601 strings — the query key uses them
 * verbatim for cache stability. `GET /posts/calendar` returns `{ items }`,
 * mapped to `Post` by fetchCalendar.
 */
export function useCalendar(start: string, end: string) {
  return useQuery<Post[]>({
    queryKey: ['calendar', start, end],
    enabled: Boolean(start && end),
    queryFn: () => fetchCalendar(start, end),
  });
}
