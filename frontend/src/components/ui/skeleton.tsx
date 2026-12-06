import { cn } from '@/lib/utils';

/**
 * Loading skeleton primitive. Use to wrap data surfaces while loading —
 * every page must show skeletons rather than blank space (§6.2, §18.3).
 */
export function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>): JSX.Element {
  return (
    <div
      className={cn('animate-pulse rounded-md bg-muted', className)}
      aria-hidden="true"
      {...props}
    />
  );
}
