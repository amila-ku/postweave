/**
 * Per-card event payload types emitted by AG-UI cards via `onEvent`.
 *
 * The frontend cards never call the API directly. They emit a typed event
 * which `AgUiRenderer` forwards to the agent via `POST /compose/event`.
 *
 * Backend payload shapes are mirrored here so call sites get full type
 * inference (CLAUDE.md §16.2).
 */

import type { Platform } from '@/types/platform';

export type {
  A2UiComponent,
  A2UiPayload,
  AgUiEvent,
  ChatMessage,
  ChatRole,
  ComponentEventPayload,
} from '@/types/a2ui';

export interface PlatformSelectedPayload {
  platforms: Platform[];
}

export interface ComposerUpdatedPayload {
  drafts: Partial<Record<Platform, string>>;
  scheduled_at: string | null;
}

export interface TimeSlotSelectedPayload {
  iso: string;
}

export interface MediaSelectedPayload {
  ids: string[];
}

export interface MediaUploadedPayload {
  id: string;
  cdn_url: string;
  mime_type: string;
}

export interface SchedulePostPayload {
  drafts: Partial<Record<Platform, string>>;
  scheduled_at: string;
  platforms: Platform[];
  media_ids: string[];
}

export interface PostScheduledMetaPayload {
  post_id: string;
  scheduled_at: string;
  platforms: Platform[];
}

export interface ConfirmationActionPayload {
  post_id: string;
  action: 'edit' | 'reschedule' | 'cancel';
}

/** Generic envelope passed to `useComponentEvent`. */
export interface ComponentEventEnvelope<P = unknown> {
  componentId: string;
  event: string;
  payload: P;
}

/** Callback signature every AG-UI card receives. */
export type AgUiCardEventHandler = (event: string, payload: unknown) => void;
