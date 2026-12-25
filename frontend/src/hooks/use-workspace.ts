'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';

/**
 * The active workspace (the one in the access token) and the caller's role.
 *
 * - `useCurrentWorkspace()` → `GET /workspaces/current`
 * - `useUpdateWorkspace()` → `PATCH /workspaces/current` (owner only)
 */

export type WorkspaceRole = 'OWNER' | 'EDITOR' | 'VIEWER';

export interface CurrentWorkspace {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  /** IANA timezone (ADR-008). */
  default_timezone: string;
  created_at: string | null;
  role: WorkspaceRole;
}

/** Fields to change; omitted fields stay as they are. */
export interface UpdateWorkspaceInput {
  name?: string;
  default_timezone?: string;
}

const CURRENT_WORKSPACE_KEY = ['workspace', 'current'] as const;

export async function fetchCurrentWorkspace(): Promise<CurrentWorkspace> {
  return api.get('workspaces/current').json<CurrentWorkspace>();
}

export async function updateCurrentWorkspace(
  input: UpdateWorkspaceInput,
): Promise<CurrentWorkspace> {
  return api.patch('workspaces/current', { json: input }).json<CurrentWorkspace>();
}

export function useCurrentWorkspace() {
  return useQuery<CurrentWorkspace>({
    queryKey: CURRENT_WORKSPACE_KEY,
    queryFn: fetchCurrentWorkspace,
  });
}

export function useUpdateWorkspace() {
  const queryClient = useQueryClient();
  return useMutation<CurrentWorkspace, Error, UpdateWorkspaceInput>({
    mutationFn: updateCurrentWorkspace,
    onSuccess: (workspace) => {
      queryClient.setQueryData(CURRENT_WORKSPACE_KEY, workspace);
    },
  });
}
