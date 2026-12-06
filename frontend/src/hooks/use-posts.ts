'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';
import type { Platform } from '@/types/platform';

/**
 * Post CRUD + scheduling hooks. After any mutation, both the calendar and
 * queue caches are invalidated (CLAUDE.md §6.2).
 */

export type PostStatus =
  | 'DRAFT'
  | 'SCHEDULED'
  | 'PUBLISHING'
  | 'PUBLISHED'
  | 'FAILED';

export interface PlatformVariant {
  platform: Platform;
  content: string;
  media_asset_ids?: string[];
  channel_id?: string;
}

export interface Post {
  id: string;
  workspace_id: string;
  status: PostStatus;
  scheduled_at: string | null;
  published_at: string | null;
  content: string;
  variants: PlatformVariant[];
  platforms: Platform[];
  created_at: string;
  updated_at: string;
}

export interface CreatePostInput {
  content: string;
  variants?: PlatformVariant[];
  platforms?: Platform[];
}

export interface UpdatePostInput {
  id: string;
  content?: string;
  variants?: PlatformVariant[];
  platforms?: Platform[];
}

export interface SchedulePostInput {
  id: string;
  scheduled_at: string; // ISO8601 UTC
}

function invalidatePostCaches(queryClient: ReturnType<typeof useQueryClient>): void {
  queryClient.invalidateQueries({ queryKey: ['calendar'] });
  queryClient.invalidateQueries({ queryKey: ['queue'] });
  queryClient.invalidateQueries({ queryKey: ['post'] });
}

export function usePost(id: string | undefined) {
  return useQuery<Post>({
    queryKey: ['post', id],
    enabled: Boolean(id),
    queryFn: async () => api.get(`posts/${id}`).json<Post>(),
  });
}

export function useCreatePost() {
  const queryClient = useQueryClient();
  return useMutation<Post, Error, CreatePostInput>({
    mutationFn: async (input) =>
      api.post('posts', { json: input }).json<Post>(),
    onSuccess: () => invalidatePostCaches(queryClient),
  });
}

export function useUpdatePost() {
  const queryClient = useQueryClient();
  return useMutation<Post, Error, UpdatePostInput>({
    mutationFn: async ({ id, ...body }) =>
      api.patch(`posts/${id}`, { json: body }).json<Post>(),
    onSuccess: (post) => {
      queryClient.setQueryData(['post', post.id], post);
      invalidatePostCaches(queryClient);
    },
  });
}

export function useSchedulePost() {
  const queryClient = useQueryClient();
  return useMutation<Post, Error, SchedulePostInput>({
    mutationFn: async ({ id, scheduled_at }) =>
      api
        .post(`posts/${id}/schedule`, { json: { scheduled_at } })
        .json<Post>(),
    onSuccess: (post) => {
      queryClient.setQueryData(['post', post.id], post);
      invalidatePostCaches(queryClient);
    },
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
