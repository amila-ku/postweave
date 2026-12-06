'use client';

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { EmptyState } from '@/components/shared/EmptyState';

export interface EngagementPoint {
  date: string;
  engagement: number;
}

interface EngagementChartProps {
  data?: EngagementPoint[];
  height?: number;
}

/**
 * Time-series engagement chart (Recharts). Renders an inline `EmptyState`
 * when no data has been recorded yet
 * (CLAUDE.md §6 analytics/EngagementChart).
 */
export function EngagementChart({
  data,
  height = 280,
}: EngagementChartProps): JSX.Element {
  if (!data || data.length === 0) {
    return (
      <EmptyState
        title="No engagement yet"
        description="Engagement metrics appear here after posts have been live for at least 24 hours."
      />
    );
  }

  return (
    <div
      className="rounded-lg border border-border bg-background p-4"
      style={{ height }}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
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
          <Line
            type="monotone"
            dataKey="engagement"
            stroke="#7F77DD"
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
