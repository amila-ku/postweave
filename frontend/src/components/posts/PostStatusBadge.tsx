import { cn } from '@/lib/utils';

export type PostStatus =
  | 'DRAFT'
  | 'SCHEDULED'
  | 'PUBLISHING'
  | 'PUBLISHED'
  | 'FAILED';

const STATUS_STYLES: Record<PostStatus, string> = {
  DRAFT: 'bg-gray-100 text-gray-600 border-gray-300',
  SCHEDULED: 'bg-brand-50 text-brand-800 border-brand-200',
  PUBLISHING: 'bg-amber-50 text-amber-700 border-amber-200',
  PUBLISHED: 'bg-green-50 text-green-700 border-green-200',
  FAILED: 'bg-red-50 text-red-700 border-red-200',
};

const STATUS_LABELS: Record<PostStatus, string> = {
  DRAFT: 'Draft',
  SCHEDULED: 'Scheduled',
  PUBLISHING: 'Publishing',
  PUBLISHED: 'Published',
  FAILED: 'Failed',
};

interface PostStatusBadgeProps {
  status: PostStatus;
  className?: string;
}

/**
 * Canonical post status pill. Never inline these colours elsewhere
 * (CLAUDE.md §17.7).
 */
export function PostStatusBadge({ status, className }: PostStatusBadgeProps): JSX.Element {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium',
        STATUS_STYLES[status],
        className,
      )}
      aria-label={`Post status: ${STATUS_LABELS[status]}`}
    >
      {STATUS_LABELS[status]}
    </span>
  );
}
