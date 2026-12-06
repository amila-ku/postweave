'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '@/lib/api';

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

const ACCESS_TOKEN_KEY = 'postweave:access_token';
const REFRESH_TOKEN_KEY = 'postweave:refresh_token';

export function storeTokens(tokens: AuthTokens): void {
  if (typeof window === 'undefined') return;
  window.localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  if (tokens.refresh_token) {
    window.localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
  }
}

export function clearTokens(): void {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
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
    mutationFn: async (input) =>
      api.post('auth/login', { json: input }).json<AuthResponse>(),
    onSuccess: (data) => {
      storeTokens(data.tokens);
      queryClient.setQueryData(['auth', 'me'], data.user);
    },
  });
}

export function useSignup() {
  const queryClient = useQueryClient();
  return useMutation<AuthResponse, Error, SignupInput>({
    mutationFn: async (input) =>
      api.post('auth/signup', { json: input }).json<AuthResponse>(),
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
      try {
        await api.post('auth/logout').json();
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
