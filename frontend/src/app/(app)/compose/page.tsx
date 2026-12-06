'use client';

import { useEffect, useState } from 'react';

import { PageHeader } from '@/components/layout/PageHeader';
import { ConversationalComposer } from '@/components/compose/ConversationalComposer';
import { ErrorBoundary } from '@/components/shared/ErrorBoundary';
import { Skeleton } from '@/components/ui/skeleton';
import { useComposeStore } from '@/stores/compose-store';

/**
 * Default landing page after login (CLAUDE.md §18.1, ADR-015).
 *
 * Chat-first compose surface — no separate form-based editor.
 */
export default function ComposePage(): JSX.Element {
  const [hydrated, setHydrated] = useState(false);
  const sessionId = useComposeStore((s) => s.sessionId);
  const startSession = useComposeStore((s) => s.startSession);

  useEffect(() => {
    if (!sessionId) startSession();
    setHydrated(true);
  }, [sessionId, startSession]);

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Compose" />
      <div className="-mx-6 -mb-6 flex-1 overflow-hidden border-t border-gray-200">
        <ErrorBoundary>
          {hydrated ? <ConversationalComposer /> : <ComposeLoadingSkeleton />}
        </ErrorBoundary>
      </div>
    </div>
  );
}

/**
 * Loading skeleton — 3 chat bubble shapes (§18.3). Shown briefly on first
 * mount before the store hydrates.
 */
function ComposeLoadingSkeleton(): JSX.Element {
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4 px-4 py-6" aria-hidden="true">
      <Skeleton className="h-10 w-3/4 rounded-lg rounded-tl-sm" />
      <Skeleton className="ml-auto h-8 w-1/2 rounded-lg rounded-tr-sm" />
      <Skeleton className="h-16 w-3/4 rounded-lg rounded-tl-sm" />
    </div>
  );
}
