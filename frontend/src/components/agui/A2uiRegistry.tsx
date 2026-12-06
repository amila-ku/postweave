'use client';

import type { ComponentType } from 'react';
import type { z } from 'zod';

import {
  PlatformPicker,
  PlatformPickerPropsSchema,
} from './cards/PlatformPicker';
import {
  PostComposer,
  PostComposerPropsSchema,
} from './cards/PostComposer';
import {
  TimeSlotSuggestion,
  TimeSlotSuggestionPropsSchema,
} from './cards/TimeSlotSuggestion';
import {
  PostPreview,
  PostPreviewPropsSchema,
} from './cards/PostPreview';
import {
  MediaPicker,
  MediaPickerPropsSchema,
} from './cards/MediaPicker';
import {
  ScheduleConfirmation,
  ScheduleConfirmationPropsSchema,
} from './cards/ScheduleConfirmation';

/**
 * Hard allowlist of A2UI component types (ADR-015 / CLAUDE.md §16.3).
 *
 * Rules:
 *   1. No default / catch-all case anywhere. Unknown `type` → log + null.
 *   2. Every entry has a Zod schema. Props are validated before mount.
 *   3. Additions require an ADR update.
 */
export interface ComponentEntry {
  schema: z.ZodType;
  component: ComponentType<Record<string, unknown>>;
}

export const A2UI_REGISTRY = {
  PlatformPicker: {
    schema: PlatformPickerPropsSchema,
    component: PlatformPicker as unknown as ComponentType<Record<string, unknown>>,
  },
  PostComposer: {
    schema: PostComposerPropsSchema,
    component: PostComposer as unknown as ComponentType<Record<string, unknown>>,
  },
  TimeSlotSuggestion: {
    schema: TimeSlotSuggestionPropsSchema,
    component: TimeSlotSuggestion as unknown as ComponentType<Record<string, unknown>>,
  },
  PostPreview: {
    schema: PostPreviewPropsSchema,
    component: PostPreview as unknown as ComponentType<Record<string, unknown>>,
  },
  MediaPicker: {
    schema: MediaPickerPropsSchema,
    component: MediaPicker as unknown as ComponentType<Record<string, unknown>>,
  },
  ScheduleConfirmation: {
    schema: ScheduleConfirmationPropsSchema,
    component: ScheduleConfirmation as unknown as ComponentType<Record<string, unknown>>,
  },
} as const satisfies Record<string, ComponentEntry>;

export type A2uiType = keyof typeof A2UI_REGISTRY;

/** Type guard for the registry — narrows unknown strings safely. */
export function isRegisteredType(value: string): value is A2uiType {
  return Object.prototype.hasOwnProperty.call(A2UI_REGISTRY, value);
}
