'use client';

import StarterKit from '@tiptap/starter-kit';
import { EditorContent, useEditor, type Editor } from '@tiptap/react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { z } from 'zod';

import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { cn } from '@/lib/utils';
import {
  PLATFORM_CHAR_LIMITS,
  PLATFORM_LABELS,
  PLATFORMS,
  type Platform,
} from '@/types/platform';
import type { AgUiCardEventHandler } from '../events/agui-event-types';

const platformRecord = z.record(z.enum(PLATFORMS), z.string()).default({});
const platformNumberRecord = z
  .record(z.enum(PLATFORMS), z.number())
  .default(PLATFORM_CHAR_LIMITS);

export const PostComposerPropsSchema = z.object({
  platforms: z.array(z.enum(PLATFORMS)).default([...PLATFORMS]),
  draft: platformRecord,
  // The agent may send null when it has no time to suggest.
  suggested_time: z.string().nullish(),
  char_limits: platformNumberRecord,
});

/**
 * Build the `composer_updated` payload.
 *
 * `scheduled_at` is included only when the time field differs from the last
 * value sent (or the initial value). The backend keeps its stored time when
 * the key is absent, so a time slot picked in another card survives later
 * text edits. Clearing the field sends `null`.
 */
export function composerEventPayload(
  drafts: Partial<Record<Platform, string>>,
  scheduledAt: string,
  lastSentTime: string,
): { drafts: Partial<Record<Platform, string>>; scheduled_at?: string | null } {
  if (scheduledAt === lastSentTime) return { drafts };
  return { drafts, scheduled_at: scheduledAt || null };
}

export type PostComposerProps = z.infer<typeof PostComposerPropsSchema> & {
  onEvent?: AgUiCardEventHandler;
};

interface PerPlatformDraftProps {
  active: boolean;
  initialContent: string;
  limit: number;
  onChange: (text: string) => void;
}

function PerPlatformDraft({
  active,
  initialContent,
  limit,
  onChange,
}: PerPlatformDraftProps): JSX.Element {
  const editor = useEditor({
    extensions: [StarterKit],
    content: initialContent || '',
    editorProps: {
      attributes: {
        class: cn(
          'min-h-[80px] w-full max-w-none p-3 text-sm leading-relaxed text-gray-900',
          'focus:outline-none',
        ),
        'aria-label': 'Post content editor',
      },
    },
    onUpdate({ editor: ed }) {
      onChange(ed.getText());
    },
    immediatelyRender: false,
  }) as Editor | null;

  const length = editor?.getText().length ?? initialContent.length;
  const over = length > limit;

  return (
    <div className={cn('rounded-md border border-gray-200', !active && 'hidden')}>
      <EditorContent editor={editor} />
      <div
        className={cn(
          'flex justify-end border-t border-gray-100 px-3 py-1 font-mono text-xs',
          over ? 'text-red-600' : 'text-muted-foreground',
        )}
        aria-live="polite"
      >
        {length} / {limit}
      </div>
    </div>
  );
}

/**
 * Per-platform post composer. Tabs for each selected platform, with a Tiptap
 * editor + char counter sourced from `PLATFORM_CHAR_LIMITS`. Datetime input
 * controls scheduling.
 *
 * Emits `composer_updated` with `{ drafts, scheduled_at }` whenever any field
 * changes — the agent decides when to act on it.
 */
export function PostComposer({
  platforms,
  draft,
  suggested_time,
  char_limits,
  onEvent,
}: PostComposerProps): JSX.Element {
  const [activeTab, setActiveTab] = useState<Platform>(() => platforms[0] ?? 'instagram');
  const [drafts, setDrafts] = useState<Partial<Record<Platform, string>>>(() => ({ ...draft }));
  const [scheduledAt, setScheduledAt] = useState<string>(suggested_time ?? '');
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  // Push debounced updates upstream. The time is sent only when the user
  // changed it, so a text edit can't overwrite a time picked elsewhere.
  const debounceRef = useRef<number | null>(null);
  const lastSentTimeRef = useRef<string>(scheduledAt);
  useEffect(() => {
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      const payload = composerEventPayload(drafts, scheduledAt, lastSentTimeRef.current);
      lastSentTimeRef.current = scheduledAt;
      onEventRef.current?.('composer_updated', payload);
    }, 250);
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, [drafts, scheduledAt]);

  const limits = useMemo<Record<Platform, number>>(
    () => ({ ...PLATFORM_CHAR_LIMITS, ...char_limits }),
    [char_limits],
  );

  function setPlatformDraft(platform: Platform, text: string): void {
    setDrafts((prev) => ({ ...prev, [platform]: text }));
  }

  return (
    <div className="space-y-3">
      <div role="tablist" aria-label="Per-platform drafts" className="flex flex-wrap gap-1">
        {platforms.map((p) => {
          const active = p === activeTab;
          return (
            <button
              key={p}
              role="tab"
              type="button"
              aria-selected={active}
              onClick={() => setActiveTab(p)}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
                active
                  ? 'border-brand-400 bg-brand-50 text-brand-800'
                  : 'border-gray-200 bg-white text-gray-600 hover:bg-brand-50/40',
              )}
            >
              <PlatformIcon platform={p} className="h-3.5 w-3.5" />
              <span>{PLATFORM_LABELS[p]}</span>
            </button>
          );
        })}
      </div>

      {platforms.map((p) => (
        <PerPlatformDraft
          key={p}
          active={p === activeTab}
          initialContent={drafts[p] ?? ''}
          limit={limits[p] ?? PLATFORM_CHAR_LIMITS[p]}
          onChange={(text) => setPlatformDraft(p, text)}
        />
      ))}

      <div className="flex items-center justify-between gap-3 text-xs">
        <label className="flex items-center gap-2 text-muted-foreground" htmlFor="composer-datetime">
          Schedule for
        </label>
        <input
          id="composer-datetime"
          type="datetime-local"
          value={scheduledAt}
          onChange={(e) => setScheduledAt(e.target.value)}
          className={cn(
            'rounded-md border border-input bg-background px-2 py-1 text-xs',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
          )}
        />
      </div>
    </div>
  );
}
