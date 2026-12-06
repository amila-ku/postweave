import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';

interface MetricsCardProps {
  label: string;
  value: ReactNode;
  /** Percentage change vs previous period (signed). */
  trend?: number;
  /** Optional human-readable trend caption. */
  trendLabel?: string;
  className?: string;
}

/**
 * Single dashboard metric — big number + label + trend
 * (CLAUDE.md §6 analytics/MetricsCard).
 */
export function MetricsCard({
  label,
  value,
  trend,
  trendLabel,
  className,
}: MetricsCardProps): JSX.Element {
  const hasTrend = typeof trend === 'number';
  const positive = (trend ?? 0) >= 0;
  const TrendIcon = positive ? ArrowUpRight : ArrowDownRight;

  return (
    <div
      className={cn(
        'flex flex-col gap-2 rounded-lg border border-border bg-background p-4',
        className,
      )}
    >
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <p className="text-xl font-medium text-foreground">{value}</p>
      {hasTrend ? (
        <p
          className={cn(
            'inline-flex items-center gap-1 text-xs',
            positive ? 'text-green-700' : 'text-red-600',
          )}
        >
          <TrendIcon className="h-3 w-3" aria-hidden="true" />
          {Math.abs(trend ?? 0).toFixed(1)}%{trendLabel ? ` ${trendLabel}` : ''}
        </p>
      ) : null}
    </div>
  );
}
