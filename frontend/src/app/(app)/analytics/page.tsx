'use client';

import Link from 'next/link';
import { BarChart3 } from 'lucide-react';

import { PageHeader } from '@/components/layout/PageHeader';
import { EngagementChart } from '@/components/analytics/EngagementChart';
import { MetricsCard } from '@/components/analytics/MetricsCard';
import { PlatformBreakdown } from '@/components/analytics/PlatformBreakdown';
import { EmptyState } from '@/components/shared/EmptyState';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useQueue } from '@/hooks/use-queue';

/**
 * Engagement dashboard. Until the backend analytics endpoint is wired, this
 * page surfaces an `EmptyState` whenever the workspace has no published posts
 * (proxy: `useQueue` returning zero items) — see CLAUDE.md §18.2 / §18.3.
 */
export default function AnalyticsPage(): JSX.Element {
  // Proxy: until /analytics endpoint exists, treat an empty queue as "no
  // posts at all". The empty state messaging stays correct either way.
  const { data, isLoading } = useQueue(1);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6">
        <PageHeader title="Analytics" description="Engagement across all channels." />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-72 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  const hasAny = (data?.length ?? 0) > 0;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Analytics" description="Engagement across all channels." />

      {!hasAny ? (
        <EmptyState
          icon={<BarChart3 className="h-8 w-8" aria-hidden="true" />}
          title="No published posts yet"
          description="Analytics appear once posts go live. Get started by drafting a post."
          cta={
            <Button asChild>
              <Link href={'/compose' as never}>Go to compose</Link>
            </Button>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <MetricsCard label="Impressions" value="—" />
            <MetricsCard label="Engagements" value="—" />
            <MetricsCard label="Reach" value="—" />
            <MetricsCard label="Link clicks" value="—" />
          </div>
          <EngagementChart />
          <PlatformBreakdown />
        </>
      )}
    </div>
  );
}
