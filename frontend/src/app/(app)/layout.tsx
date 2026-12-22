'use client';

import { useRouter } from 'next/navigation';
import { useEffect, type ReactNode } from 'react';

import { AppShell } from '@/components/layout/AppShell';
import { LoadingSpinner } from '@/components/shared/LoadingSpinner';
import { TokenBootstrap } from '@/components/shared/TokenBootstrap';
import { useCurrentUser } from '@/hooks/use-auth';
import { getErrorStatus } from '@/lib/api';

/**
 * Protected route-group layout. Bootstraps the API client token accessor and
 * gates every page on a successful `/auth/me` lookup — 401 → /login
 * (CLAUDE.md §18).
 */
export default function AppLayout({
  children,
}: {
  children: ReactNode;
}): JSX.Element {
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
  const { data, isLoading, isError, error, refetch } = useCurrentUser();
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
