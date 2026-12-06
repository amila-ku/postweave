'use client';

import {
  eachDayOfInterval,
  endOfMonth,
  endOfWeek,
  format,
  isSameDay,
  isSameMonth,
  startOfMonth,
  startOfWeek,
} from 'date-fns';
import { useMemo, useState } from 'react';

import { PostPreviewModal } from '@/components/posts/PostPreviewModal';
import { CalendarPostPill } from '@/components/scheduler/CalendarPostPill';
import { cn } from '@/lib/utils';
import type { Post } from '@/hooks/use-posts';

interface CalendarViewProps {
  posts: Post[];
  /** The first day of the month being shown (anchor). */
  month: Date;
}

const MAX_VISIBLE = 3;

function groupByDay(posts: Post[]): Map<string, Post[]> {
  const map = new Map<string, Post[]>();
  for (const p of posts) {
    if (!p.scheduled_at) continue;
    const key = format(new Date(p.scheduled_at), 'yyyy-MM-dd');
    const bucket = map.get(key) ?? [];
    bucket.push(p);
    map.set(key, bucket);
  }
  // Sort each day's posts by scheduled_at ascending.
  for (const bucket of map.values()) {
    bucket.sort((a, b) => {
      const at = a.scheduled_at ? new Date(a.scheduled_at).getTime() : 0;
      const bt = b.scheduled_at ? new Date(b.scheduled_at).getTime() : 0;
      return at - bt;
    });
  }
  return map;
}

/**
 * Month grid calendar with platform-coloured post pills (CLAUDE.md §6
 * scheduler/CalendarView, §17.9). Overflowing posts collapse to "+N more".
 */
export function CalendarView({ posts, month }: CalendarViewProps): JSX.Element {
  const [selected, setSelected] = useState<Post | null>(null);
  const [open, setOpen] = useState(false);

  const days = useMemo(() => {
    const start = startOfWeek(startOfMonth(month), { weekStartsOn: 0 });
    const end = endOfWeek(endOfMonth(month), { weekStartsOn: 0 });
    return eachDayOfInterval({ start, end });
  }, [month]);

  const byDay = useMemo(() => groupByDay(posts), [posts]);
  const today = new Date();

  const handleClick = (post: Post): void => {
    setSelected(post);
    setOpen(true);
  };

  return (
    <>
      <div className="overflow-hidden rounded-lg border border-border bg-background">
        <div className="grid grid-cols-7 border-b border-border bg-muted text-xs font-medium text-muted-foreground">
          {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => (
            <div key={d} className="px-2 py-2 text-center">
              {d}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7">
          {days.map((day) => {
            const key = format(day, 'yyyy-MM-dd');
            const dayPosts = byDay.get(key) ?? [];
            const visible = dayPosts.slice(0, MAX_VISIBLE);
            const overflow = dayPosts.length - visible.length;
            const muted = !isSameMonth(day, month);
            const isToday = isSameDay(day, today);

            return (
              <div
                key={key}
                className={cn(
                  'flex min-h-[110px] flex-col gap-1 border-b border-r border-border p-2',
                  muted && 'bg-muted/40',
                )}
              >
                <div
                  className={cn(
                    'flex items-center justify-between text-xs',
                    muted ? 'text-muted-foreground/70' : 'text-muted-foreground',
                  )}
                >
                  <span
                    className={cn(
                      isToday &&
                        'inline-flex h-5 w-5 items-center justify-center rounded-full bg-brand-400 font-medium text-white',
                    )}
                  >
                    {format(day, 'd')}
                  </span>
                </div>
                <div className="flex flex-col gap-1">
                  {visible.map((p) => (
                    <CalendarPostPill key={p.id} post={p} onClick={handleClick} />
                  ))}
                  {overflow > 0 ? (
                    <span className="px-1 text-xs text-muted-foreground">
                      +{overflow} more
                    </span>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <PostPreviewModal post={selected} open={open} onOpenChange={setOpen} />
    </>
  );
}
