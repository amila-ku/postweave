/**
 * Backend post payloads → the frontend `Post` view model.
 *
 * The API (backend/modules/posts/interface_adapters/presenters.py) returns:
 * - `GET /posts/{id}`: a full post with `content` as a per-platform dict;
 * - `GET /posts/calendar` and `/posts/queue`: `{ items: [...] }` of list items
 *   keyed `post_id` rather than `id`;
 * - create/update responses: partial posts.
 *
 * `content` is `{ <platform>: { text, media_asset_ids }, ... }` and may carry
 * internal keys starting with `_` (e.g. `_target_channel_ids`), which are
 * ignored here. Components only ever see the `Post` shape below.
 */

import { PLATFORMS, type Platform } from '@/types/platform';

export type PostStatus = 'DRAFT' | 'SCHEDULED' | 'PUBLISHING' | 'PUBLISHED' | 'FAILED';

/** Per-platform content as stored by the backend. */
export type PostContent = Record<string, unknown>;

export interface PlatformVariant {
  platform: Platform;
  content: string;
  media_asset_ids?: string[];
}

/** What components render. Built by `toPost()`; never sent to the API. */
export interface Post {
  id: string;
  status: PostStatus;
  scheduled_at: string | null;
  user_timezone: string | null;
  /** Preview text: the first platform's text. */
  content: string;
  variants: PlatformVariant[];
  platforms: Platform[];
  workspace_id?: string;
  /** Channels the post publishes to. */
  target_channel_ids: string[];
  created_at?: string | null;
  updated_at?: string | null;
}

// ---- API shapes -------------------------------------------------------------

/** `GET /posts/{id}` (PostResponse) and the create/update responses. */
export interface ApiPost {
  id: string;
  status: PostStatus;
  content: PostContent;
  workspace_id?: string;
  target_channel_ids?: string[];
  scheduled_at_utc?: string | null;
  user_timezone?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

/** An item of `GET /posts/calendar` or `GET /posts/queue`. */
export interface ApiPostListItem {
  post_id: string;
  status: PostStatus;
  content: PostContent;
  scheduled_at_utc: string | null;
  user_timezone: string | null;
  /** Channels the post publishes to. Missing from older API versions. */
  target_channel_ids?: string[];
}

export interface ApiPostList {
  items: ApiPostListItem[];
}

/** `POST /posts/{id}/schedule` response. */
export interface ApiScheduledPost {
  id: string;
  status: PostStatus;
  scheduled_at_utc: string;
  user_timezone: string;
  post_channel_ids: string[];
}

// ---- Mapping ----------------------------------------------------------------

const isPlatform = (key: string): key is Platform => (PLATFORMS as readonly string[]).includes(key);

function variantText(value: Record<string, unknown>): string {
  const text = value['text'] ?? value['caption'];
  return typeof text === 'string' ? text : '';
}

/** Per-platform variants from a backend `content` dict, in a stable platform order. */
export function variantsFromContent(content: PostContent | null | undefined): PlatformVariant[] {
  if (!content || typeof content !== 'object') return [];
  return PLATFORMS.filter((p) => {
    const value = content[p];
    return value !== null && typeof value === 'object';
  }).map((platform) => {
    const value = content[platform] as Record<string, unknown>;
    const media = value['media_asset_ids'];
    return {
      platform,
      content: variantText(value),
      ...(Array.isArray(media) ? { media_asset_ids: media.map(String) } : {}),
    };
  });
}

/** Backend `content` dict from variants (for create/update requests). */
export function contentFromVariants(variants: PlatformVariant[]): PostContent {
  const content: PostContent = {};
  for (const v of variants) {
    if (!isPlatform(v.platform)) continue;
    content[v.platform] = {
      text: v.content,
      media_asset_ids: v.media_asset_ids ?? [],
    };
  }
  return content;
}

/** Map any backend post payload to the `Post` view model. */
export function toPost(raw: ApiPost | ApiPostListItem): Post {
  const variants = variantsFromContent(raw.content);
  const full = 'id' in raw ? raw : undefined;
  return {
    id: full ? full.id : (raw as ApiPostListItem).post_id,
    status: raw.status,
    scheduled_at: raw.scheduled_at_utc ?? null,
    user_timezone: raw.user_timezone ?? null,
    content: variants.find((v) => v.content)?.content ?? '',
    variants,
    platforms: variants.map((v) => v.platform),
    target_channel_ids: raw.target_channel_ids ?? [],
    ...(full
      ? {
          workspace_id: full.workspace_id,
          created_at: full.created_at ?? null,
          updated_at: full.updated_at ?? null,
        }
      : {}),
  };
}

/** Map a `{ items }` list response, tolerating a missing list. */
export function toPostList(res: ApiPostList | null | undefined): Post[] {
  return (res?.items ?? []).map(toPost);
}
