import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { cn } from '@/lib/utils';
import { PLATFORM_CHAR_LIMITS, PLATFORM_LABELS, type Platform } from '@/types/platform';

interface PlatformContentVariantProps {
  platform: Platform;
  content: string;
  className?: string;
}

/**
 * Per-platform content diff view. Renders the platform identity, the rendered
 * content for that platform, and a character counter against
 * `PLATFORM_CHAR_LIMITS` (CLAUDE.md §6 posts/PlatformContentVariant).
 */
export function PlatformContentVariant({
  platform,
  content,
  className,
}: PlatformContentVariantProps): JSX.Element {
  const limit = PLATFORM_CHAR_LIMITS[platform];
  const used = content.length;
  const overLimit = used > limit;

  return (
    <section
      className={cn(
        'flex flex-col gap-2 rounded-md border border-border bg-background p-3',
        className,
      )}
      aria-label={`${PLATFORM_LABELS[platform]} content`}
    >
      <header className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <PlatformIcon platform={platform} />
          <span className="text-sm font-medium text-foreground">
            {PLATFORM_LABELS[platform]}
          </span>
        </div>
        <span
          className={cn(
            'font-mono text-xs',
            overLimit ? 'text-red-600' : 'text-muted-foreground',
          )}
        >
          {used} / {limit}
        </span>
      </header>
      <p className="whitespace-pre-wrap text-sm text-foreground">
        {content || (
          <span className="text-muted-foreground">No content for this platform yet.</span>
        )}
      </p>
    </section>
  );
}
