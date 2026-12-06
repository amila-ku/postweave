import { Facebook, Instagram, Music2, Twitter } from 'lucide-react';
import type { ComponentType, SVGProps } from 'react';

import type { Platform } from '@/types/platform';
import { cn } from '@/lib/utils';

const ICONS: Record<Platform, ComponentType<SVGProps<SVGSVGElement>>> = {
  instagram: Instagram,
  facebook: Facebook,
  tiktok: Music2,
  twitter: Twitter,
};

const COLORS: Record<Platform, string> = {
  instagram: 'text-platform-instagram',
  facebook: 'text-platform-facebook',
  tiktok: 'text-platform-tiktok',
  twitter: 'text-platform-twitter',
};

interface PlatformIconProps {
  platform: Platform;
  className?: string;
  /** Use platform-coloured icon (default). Set false for monochrome inheritance. */
  colored?: boolean;
}

/**
 * Normalised platform identity badge. Always use this — never raw emoji or
 * text abbreviations (CLAUDE.md §17.6).
 */
export function PlatformIcon({
  platform,
  className,
  colored = true,
}: PlatformIconProps): JSX.Element {
  const Icon = ICONS[platform];
  return (
    <Icon
      className={cn('h-4 w-4', colored && COLORS[platform], className)}
      aria-hidden="true"
    />
  );
}
