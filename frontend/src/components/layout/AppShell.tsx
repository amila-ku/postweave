import type { ReactNode } from 'react';

import { ChannelStatusAlert } from '@/components/channels/ChannelStatusAlert';
import { ErrorBoundary } from '@/components/shared/ErrorBoundary';

import { Sidebar } from './Sidebar';
import { TopNav } from './TopNav';

interface AppShellProps {
  children: ReactNode;
}

/**
 * Protected application shell. Sidebar (240px) + main column with top bar,
 * channel-status alert banner, and an error boundary wrapping the page
 * content (CLAUDE.md §6, §18.1).
 */
export function AppShell({ children }: AppShellProps): JSX.Element {
  return (
    <div className="flex min-h-screen w-full bg-background">
      <Sidebar />
      <div className="flex min-h-screen flex-1 flex-col">
        <TopNav />
        <ChannelStatusAlert />
        <main className="flex-1 overflow-y-auto px-6 py-6">
          <ErrorBoundary>{children}</ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
