'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';
import { clearTokens, getRefreshToken, storeTokens } from '@/lib/auth-tokens';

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
  refresh_token?: string;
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

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, void>({
    mutationFn: async () => {
      const refreshToken = getRefreshToken();
      if (!refreshToken) return;
      try {
        // Revokes the refresh token server-side (returns 204, no body).
        await api.post('auth/logout', {
          json: { refresh_token: refreshToken },
        });
      } catch {
        // Swallow — local logout still proceeds.
      }
    },
    onSettled: () => {
      clearTokens();
      queryClient.clear();
    },
  });
}
