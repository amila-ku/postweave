import type { ReactNode } from 'react';

import { TokenBootstrap } from '@/components/shared/TokenBootstrap';

/**
 * Auth route group layout. Renders a centered card surface and bootstraps
 * the API client's token accessor (CLAUDE.md §18).
 */
export default function AuthLayout({
  children,
}: {
  children: ReactNode;
}): JSX.Element {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted px-4 py-12">
      <TokenBootstrap />
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <p className="text-lg font-medium tracking-tight text-foreground">
            Postweave
          </p>
          <p className="text-sm text-muted-foreground">
            Social media posting and scheduling, the calm way.
          </p>
        </div>
        <div className="rounded-lg border border-border bg-background p-6 shadow-sm">
          {children}
        </div>
      </div>
    </div>
  );
}
