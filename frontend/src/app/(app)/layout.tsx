'use client';

import { useRouter } from 'next/navigation';
import { useEffect, type ReactNode } from 'react';

import { AppShell } from '@/components/layout/AppShell';
import { LoadingSpinner } from '@/components/shared/LoadingSpinner';
import { TokenBootstrap } from '@/components/shared/TokenBootstrap';
import { useCurrentUser } from '@/hooks/use-auth';
import { ApiError } from '@/lib/api';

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
  const { data, isLoading, isError, error } = useCurrentUser();

  useEffect(() => {
    if (!isError) return;
    const status =
      error instanceof ApiError ? error.status : (error as { status?: number })?.status;
    if (status === 401 || status === 403) {
      router.replace('/login');
    }
  }, [isError, error, router]);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingSpinner label="Loading workspace" />
      </div>
    );
  }

  if (!data) {
    // Either an error (redirect already issued) or no user — render nothing.
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Redirecting…
      </div>
    );
  }

  return <>{children}</>;
}
