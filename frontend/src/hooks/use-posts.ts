'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';
import {
  type ApiPost,
  type ApiPostList,
  type ApiScheduledPost,
  contentFromVariants,
  type PlatformVariant,
  type Post,
  toPost,
  toPostList,
} from '@/lib/post-mapping';

export type { PlatformVariant, Post, PostStatus } from '@/lib/post-mapping';

/**
 * Post CRUD + scheduling hooks. Every response is mapped to the `Post` view
 * model by lib/post-mapping.ts, so components don't depend on the API shape.
 * After any mutation, the calendar, queue and post caches are invalidated
 * (CLAUDE.md §6.2).
 */

export interface CreatePostInput {
  variants: PlatformVariant[];
  target_channel_ids?: string[];
}

export interface UpdatePostInput {
  id: string;
  variants?: PlatformVariant[];
  target_channel_ids?: string[];
}

export interface SchedulePostInput {
  id: string;
  /** ISO 8601 with any offset; sent to the API converted to UTC. */
  scheduled_at_utc: string;
  /** IANA zone the user picked the time in. Defaults to the browser's. */
  user_timezone?: string;
  target_channel_ids?: string[];
}

const browserTimeZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

// ---- Fetchers (exported for tests) ---------------------------------------------

export async function fetchPost(id: string): Promise<Post> {
  return toPost(await api.get(`posts/${id}`).json<ApiPost>());
}

export async function fetchCalendar(start: string, end: string): Promise<Post[]> {
  return toPostList(
    await api.get('posts/calendar', { searchParams: { start, end } }).json<ApiPostList>(),
  );
}

export async function fetchQueue(limit: number): Promise<Post[]> {
  return toPostList(await api.get('posts/queue', { searchParams: { limit } }).json<ApiPostList>());
}

export async function createPost(input: CreatePostInput): Promise<Post> {
  const body = {
    content: contentFromVariants(input.variants),
    target_channel_ids: input.target_channel_ids ?? [],
  };
  return toPost(await api.post('posts', { json: body }).json<ApiPost>());
}

export async function updatePost({
  id,
  variants,
  target_channel_ids,
}: UpdatePostInput): Promise<Post> {
  const body = {
    ...(variants ? { content: contentFromVariants(variants) } : {}),
    ...(target_channel_ids ? { target_channel_ids } : {}),
  };
  return toPost(await api.patch(`posts/${id}`, { json: body }).json<ApiPost>());
}

export async function schedulePost(input: SchedulePostInput): Promise<ApiScheduledPost> {
  const at = new Date(input.scheduled_at_utc);
  if (Number.isNaN(at.getTime())) {
    throw new RangeError(`Invalid scheduled time: ${input.scheduled_at_utc}`);
  }
  const body = {
    // The API only accepts UTC (zero offset); the user's zone travels separately.
    scheduled_at_utc: at.toISOString(),
    user_timezone: input.user_timezone ?? browserTimeZone(),
    target_channel_ids: input.target_channel_ids ?? [],
  };
  return api.post(`posts/${input.id}/schedule`, { json: body }).json<ApiScheduledPost>();
}

// ---- Hooks ------------------------------------------------------------------------

function invalidatePostCaches(queryClient: ReturnType<typeof useQueryClient>): void {
  queryClient.invalidateQueries({ queryKey: ['calendar'] });
  queryClient.invalidateQueries({ queryKey: ['queue'] });
  queryClient.invalidateQueries({ queryKey: ['post'] });
}

export function usePost(id: string | undefined) {
  return useQuery<Post>({
    queryKey: ['post', id],
    enabled: Boolean(id),
    queryFn: () => fetchPost(id as string),
  });
}

export function useCreatePost() {
  const queryClient = useQueryClient();
  return useMutation<Post, Error, CreatePostInput>({
    mutationFn: createPost,
    onSuccess: () => invalidatePostCaches(queryClient),
  });
}

export function useUpdatePost() {
  const queryClient = useQueryClient();
  return useMutation<Post, Error, UpdatePostInput>({
    mutationFn: updatePost,
    onSuccess: () => invalidatePostCaches(queryClient),
  });
}

export function useSchedulePost() {
  const queryClient = useQueryClient();
  return useMutation<ApiScheduledPost, Error, SchedulePostInput>({
    mutationFn: schedulePost,
    onSuccess: () => invalidatePostCaches(queryClient),
  });
}

export function useDeletePost() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: async (id) => {
      await api.delete(`posts/${id}`);
    },
    onSuccess: () => invalidatePostCaches(queryClient),
  });
}
