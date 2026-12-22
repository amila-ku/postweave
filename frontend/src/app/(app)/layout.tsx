'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useEffect, type ReactNode } from 'react';

import { AppShell } from '@/components/layout/AppShell';
import { LoadingSpinner } from '@/components/shared/LoadingSpinner';
import { TokenBootstrap } from '@/components/shared/TokenBootstrap';
import { useCurrentUser } from '@/hooks/use-auth';
import { getErrorStatus } from '@/lib/api';
import { SESSION_EXPIRED_EVENT } from '@/lib/auth-tokens';

/**
 * Protected route-group layout. Bootstraps the API client token accessor and
 * gates every page on a successful `/auth/me` lookup — 401 → /login
 * (CLAUDE.md §18). Expired access tokens are refreshed by the API client;
 * only when the refresh token is also rejected does the user go to /login.
 */
export default function AppLayout({ children }: { children: ReactNode }): JSX.Element {
  return (
    <>
      <TokenBootstrap />
      <AuthGate>
        <AppShell>{children}</AppShell>
      </AuthGate>
    </>
  );
}

function AuthGate({ children }: { children: ReactNode }): JSX.Element {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error, refetch } = useCurrentUser();

  // Any API call (not just /auth/me) can discover that the session is over.
  useEffect(() => {
    const onExpired = (): void => {
      queryClient.clear();
      router.replace('/login');
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [queryClient, router]);
  const status = isError ? getErrorStatus(error) : undefined;
  const unauthenticated = status === 401 || status === 403;

  useEffect(() => {
    if (unauthenticated) router.replace('/login');
  }, [unauthenticated, router]);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingSpinner label="Loading workspace" />
      </div>
    );
  }

  if (isError && !unauthenticated) {
    // API down, network error or 5xx: say so instead of pretending to redirect.
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
        <p>Couldn't reach the Postweave API{status ? ` (HTTP ${status})` : ''}.</p>
        <button
          type="button"
          onClick={() => void refetch()}
          className="rounded-md border px-3 py-1.5 text-foreground hover:bg-muted"
        >
          Try again
        </button>
      </div>
    );
  }

  if (!data) {
    // Unauthenticated: the effect above is sending the user to /login.
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Redirecting…
      </div>
    );
  }

  return <>{children}</>;
}
