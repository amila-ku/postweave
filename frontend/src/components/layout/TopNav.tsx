'use client';

import Link from 'next/link';
import { Plus } from 'lucide-react';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

interface TopNavProps {
  title?: ReactNode;
  actions?: ReactNode;
  className?: string;
}

/**
 * Application top bar — page-title slot, per-page actions, and the global
 * "+ New post" button which always routes to /compose (CLAUDE.md §6, §18.1).
 */
export function TopNav({ title, actions, className }: TopNavProps): JSX.Element {
  return (
    <div
      className={cn(
        'flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-background px-6',
        className,
      )}
    >
      <div className="min-w-0 flex-1 truncate text-sm font-medium text-foreground">
        {title}
      </div>
      <div className="flex items-center gap-2">
        {actions}
        <Button asChild>
          <Link href={'/compose' as never} aria-label="Create a new post">
            <Plus className="h-4 w-4" aria-hidden="true" />
            New post
          </Link>
        </Button>
      </div>
    </div>
  );
}
