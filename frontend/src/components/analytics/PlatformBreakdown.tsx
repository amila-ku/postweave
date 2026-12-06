'use client';

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { EmptyState } from '@/components/shared/EmptyState';
import { PLATFORMS, PLATFORM_LABELS, type Platform } from '@/types/platform';

export interface PlatformBreakdownPoint {
  date: string;
  instagram?: number;
  facebook?: number;
  tiktok?: number;
  twitter?: number;
}

interface PlatformBreakdownProps {
  data?: PlatformBreakdownPoint[];
  height?: number;
}

const PLATFORM_FILL: Record<Platform, string> = {
  instagram: '#E4405F',
  facebook: '#1877F2',
  tiktok: '#010101',
  twitter: '#1DA1F2',
};

/**
 * Stacked bar — engagement by platform over time. Renders an `EmptyState`
 * when no data is available (CLAUDE.md §6 analytics/PlatformBreakdown).
 */
export function PlatformBreakdown({
  data,
  height = 280,
}: PlatformBreakdownProps): JSX.Element {
  if (!data || data.length === 0) {
    return (
      <EmptyState
        title="No platform data yet"
        description="Per-platform breakdown appears once posts are publishing across channels."
      />
    );
  }

  return (
    <div
      className="rounded-lg border border-border bg-background p-4"
      style={{ height }}
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 12, fill: 'hsl(var(--muted-foreground))' }}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            tick={{ fontSize: 12, fill: 'hsl(var(--muted-foreground))' }}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            contentStyle={{
              borderRadius: 8,
              border: '1px solid hsl(var(--border))',
              fontSize: 12,
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {PLATFORMS.map((p) => (
            <Bar
              key={p}
              dataKey={p}
              stackId="engagement"
              name={PLATFORM_LABELS[p]}
              fill={PLATFORM_FILL[p]}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
