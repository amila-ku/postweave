/** Supported social platforms. Keep aligned with backend `platform_enum`. */
export const PLATFORMS = ['instagram', 'facebook', 'tiktok', 'twitter'] as const;
export type Platform = (typeof PLATFORMS)[number];

export const PLATFORM_LABELS: Record<Platform, string> = {
  instagram: 'Instagram',
  facebook: 'Facebook',
  tiktok: 'TikTok',
  twitter: 'X / Twitter',
};

/** Character limits per platform (current as of CLAUDE.md authoring). */
export const PLATFORM_CHAR_LIMITS: Record<Platform, number> = {
  instagram: 2200,
  facebook: 63206,
  tiktok: 2200,
  twitter: 280,
};
