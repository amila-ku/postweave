'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';
import { broadcastLogout, clearTokens, storeTokens } from '@/lib/auth-tokens';

export { clearTokens, storeTokens };

/**
 * Auth-related TanStack Query hooks.
 *
 * For the foundation we treat the bearer access token as opaque and stash it
 * in localStorage. A future iteration should swap this for NextAuth-managed
 * httpOnly cookies (see TokenBootstrap.tsx).
 */

export interface CurrentUser {
  id: string;
  email: string;
  full_name: string;
  default_workspace_id?: string;
  avatar_url?: string | null;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface SignupInput {
  email: string;
  password: string;
  full_name: string;
}

export interface AuthTokens {
  access_token: string;
  /** When the session (HttpOnly refresh cookie) ends. */
  refresh_token_expires_at?: string;
  token_type?: string;
  expires_in?: number;
}

export interface AuthResponse {
  user: CurrentUser;
  tokens: AuthTokens;
}

export function useCurrentUser() {
  return useQuery<CurrentUser>({
    queryKey: ['auth', 'me'],
    queryFn: async () => api.get('auth/me').json<CurrentUser>(),
    retry: false,
    staleTime: 60_000,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation<AuthResponse, Error, LoginInput>({
    mutationFn: async (input) => api.post('auth/login', { json: input }).json<AuthResponse>(),
    onSuccess: (data) => {
      storeTokens(data.tokens);
      queryClient.setQueryData(['auth', 'me'], data.user);
    },
  });
}

export function useSignup() {
  const queryClient = useQueryClient();
  return useMutation<AuthResponse, Error, SignupInput>({
    mutationFn: async (input) => api.post('auth/signup', { json: input }).json<AuthResponse>(),
    onSuccess: (data) => {
      storeTokens(data.tokens);
      queryClient.setQueryData(['auth', 'me'], data.user);
    },
  });
}

/**
 * Log out on the server, then locally.
 *
 * Local state is cleared only after the server confirms (204): the refresh
 * token is an HttpOnly cookie only the server can clear, so a "logout" that
 * failed would otherwise leave a cookie that silently signs the user back in.
 * On failure the mutation errors and callers should offer a retry.
 */
export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, void>({
    mutationFn: async () => {
      // Revokes the refresh token and clears its HttpOnly cookie (204).
      await api.post('auth/logout', { json: {} });
    },
    onSuccess: () => {
      broadcastLogout(); // this tab and every other open tab
      queryClient.clear();
    },
  });
}
