import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  cta?: ReactNode;
  className?: string;
}

/**
 * Empty state placeholder. Every page with potentially-empty data must use
 * this rather than rendering a blank area (CLAUDE.md §6.2, §18.2).
 */
export function EmptyState({
  icon,
  title,
  description,
  cta,
  className,
}: EmptyStateProps): JSX.Element {
  return (
    <div
      role="status"
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-border bg-background p-12 text-center',
        className,
      )}
    >
      {icon ? <div className="text-muted-foreground">{icon}</div> : null}
      <div className="space-y-1">
        <h3 className="text-lg font-medium text-foreground">{title}</h3>
        {description ? (
          <p className="max-w-sm text-sm text-muted-foreground">{description}</p>
        ) : null}
      </div>
      {cta ? <div className="mt-2">{cta}</div> : null}
    </div>
  );
}
