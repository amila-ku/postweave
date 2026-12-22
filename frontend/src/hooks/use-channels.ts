'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';
import type { Platform } from '@/types/platform';

/**
 * Channel (connected social account) hooks.
 *
 * - `useChannels()` lists the active workspace's channels.
 * - `useConnectChannel()` initiates an OAuth flow — backend returns an
 *   `authorize_url` we redirect the user to.
 * - `useDisconnectChannel()` revokes and removes a channel.
 */

export type ChannelStatus = 'ACTIVE' | 'NEEDS_RECONNECT' | 'DISCONNECTED';

export interface Channel {
  id: string;
  workspace_id: string;
  platform: Platform;
  display_name: string;
  avatar_url: string | null;
  external_account_id: string;
  status: ChannelStatus;
  /** Who holds the platform tokens (ADR-016). */
  provider?: 'direct' | 'postforme';
  scopes: string[];
  token_expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConnectChannelResponse {
  authorize_url: string;
  state: string;
}

export interface SyncChannelsResponse {
  workspace_id: string;
  platform: Platform;
  synced: number;
  channels: Channel[];
}

export function useChannels() {
  return useQuery<Channel[]>({
    queryKey: ['channels'],
    queryFn: async () =>
      api
        .get('channels')
        .json<{ data: Channel[] } | Channel[]>()
        .then((res) => (Array.isArray(res) ? res : res.data)),
  });
}

export function useConnectChannel() {
  return useMutation<ConnectChannelResponse, Error, Platform>({
    mutationFn: async (platform) =>
      api.post(`channels/${platform}/connect`).json<ConnectChannelResponse>(),
  });
}

export function useSyncChannel() {
  const queryClient = useQueryClient();
  return useMutation<SyncChannelsResponse, Error, Platform>({
    mutationFn: async (platform) =>
      api.post(`channels/${platform}/sync`).json<SyncChannelsResponse>(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['channels'] });
    },
  });
}

export function useDisconnectChannel() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: async (channelId) => {
      await api.delete(`channels/${channelId}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['channels'] });
    },
  });
}
