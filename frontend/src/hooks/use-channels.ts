'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo } from 'react';

import { api } from '@/lib/api';
import { PLATFORM_LABELS, type Platform } from '@/types/platform';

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

/** What to call a channel in the UI: its name, else its platform. */
export function channelLabel(
  channel: Pick<Channel, 'display_name' | 'platform'>,
): string {
  return channel.display_name || PLATFORM_LABELS[channel.platform];
}

/**
 * Labels for a post's target channel ids. Ids with no matching channel
 * (disconnected since the post was scheduled) are reported as `missing`.
 * Without a channel list (still loading, or the request failed) nothing
 * is resolved, so live channels are never shown as removed.
 */
export function resolveChannelNames(
  ids: readonly string[],
  channels: readonly Channel[] | undefined,
): { names: string[]; missing: number } {
  // No channel list yet (loading or failed): nothing is known to be missing.
  if (!channels) return { names: [], missing: 0 };
  const byId = new Map(channels.map((c) => [c.id, c]));
  const names: string[] = [];
  let missing = 0;
  for (const id of ids) {
    const channel = byId.get(id);
    if (channel) names.push(channelLabel(channel));
    else missing += 1;
  }
  return { names, missing };
}

/** `resolveChannelNames` against the cached channel list. */
export function useChannelNames(ids: readonly string[] | undefined): {
  names: string[];
  missing: number;
} {
  const { data } = useChannels();
  return useMemo(() => resolveChannelNames(ids ?? [], data), [ids, data]);
}

/** One-line summary, e.g. "Acme, @acme_x" or "Acme + 1 removed channel". */
export function formatChannelNames({
  names,
  missing,
}: {
  names: string[];
  missing: number;
}): string {
  const parts = [...names];
  if (missing > 0)
    parts.push(`${missing} removed channel${missing === 1 ? '' : 's'}`);
  return parts.join(', ');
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
