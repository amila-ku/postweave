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
  /** Null when the platform didn't give us a name. */
  display_name: string | null;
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

/** `GET /channels/{platform}/callback` response (OAuthCallbackResponse). */
export interface OAuthCallbackResult {
  status: 'ok' | 'error';
  channel_id?: string | null;
  platform?: Platform | null;
  display_name?: string | null;
  error?: string | null;
}

/**
 * Finish a direct OAuth connection (currently X/Twitter): hand the provider's
 * `code` and `state` to the backend. The endpoint is a GET with query params,
 * and reports provider/validation failures as `200 { status: "error" }`, so
 * that case is turned into a thrown Error here.
 */
export async function completeOAuthCallback(
  platform: Platform,
  code: string,
  state: string,
): Promise<OAuthCallbackResult> {
  const result = await api
    .get(`channels/${platform}/callback`, { searchParams: { code, state } })
    .json<OAuthCallbackResult>();
  if (result.status !== 'ok') {
    throw new Error(
      result.error || 'The platform did not complete the connection.',
    );
  }
  return result;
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
