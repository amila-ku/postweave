'use client';

import {
  addMonths,
  endOfMonth,
  format,
  startOfMonth,
  subMonths,
} from 'date-fns';
import Link from 'next/link';
import { useMemo, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';

import { PageHeader } from '@/components/layout/PageHeader';
import { CalendarView } from '@/components/scheduler/CalendarView';
import { EmptyState } from '@/components/shared/EmptyState';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useCalendar } from '@/hooks/use-calendar';

/**
 * Month-grid calendar page. Uses `useCalendar` for the visible window and
 * shows a skeleton grid while loading and an `EmptyState` for empty months
 * (CLAUDE.md §18).
 */
export default function CalendarPage(): JSX.Element {
  const [month, setMonth] = useState<Date>(() => startOfMonth(new Date()));
  const start = useMemo(() => startOfMonth(month).toISOString(), [month]);
  const end = useMemo(() => endOfMonth(month).toISOString(), [month]);

  const { data, isLoading } = useCalendar(start, end);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Calendar"
        description={format(month, 'MMMM yyyy')}
        actions={
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="icon"
              aria-label="Previous month"
              onClick={() => setMonth((m) => subMonths(m, 1))}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setMonth(startOfMonth(new Date()))}
            >
              Today
            </Button>
            <Button
              variant="outline"
              size="icon"
              aria-label="Next month"
              onClick={() => setMonth((m) => addMonths(m, 1))}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        }
      />

      {isLoading ? (
        <div className="grid grid-cols-7 gap-px overflow-hidden rounded-lg border border-border bg-border">
          {Array.from({ length: 35 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-none bg-background" />
          ))}
        </div>
      ) : !data || data.length === 0 ? (
        <EmptyState
          icon={<CalendarDays className="h-8 w-8" aria-hidden="true" />}
          title="No posts scheduled yet"
          description="Open the composer to draft your first scheduled post."
          cta={
            <Button asChild>
              <Link href={'/compose' as never}>Start composing</Link>
            </Button>
          }
        />
      ) : (
        <CalendarView posts={data} month={month} />
      )}
    </div>
  );
}
