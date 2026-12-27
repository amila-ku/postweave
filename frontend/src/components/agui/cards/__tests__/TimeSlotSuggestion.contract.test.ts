// @vitest-environment node
//
// Pins TimeSlotSuggestion to the props the backend's `suggest_time_slots`
// tool emits (backend/modules/compose/interface_adapters/tools/suggest_time_slots.py).
// The two drifted apart once (iso_utc/score), so the card was rejected and
// never shown.
import { describe, expect, it } from 'vitest';

import { TimeSlotSuggestionPropsSchema } from '../TimeSlotSuggestion';

describe('TimeSlotSuggestion props contract', () => {
  it('accepts the props the backend suggest_time_slots tool emits', () => {
    const backendProps = {
      platform: 'instagram',
      timezone: 'Asia/Colombo',
      slots: [
        { label: 'Best in the morning', iso: '2027-01-05T04:30:00+00:00', engagement_score: 0.92 },
        { label: 'Tomorrow morning', iso: '2027-01-06T04:30:00+00:00', engagement_score: 0.74 },
      ],
    };
    expect(TimeSlotSuggestionPropsSchema.safeParse(backendProps).success).toBe(true);
  });

  it('rejects the old slot keys so a regression is caught', () => {
    const oldProps = {
      slots: [{ label: 'Best in the morning', iso_utc: '2027-01-05T04:30:00+00:00', score: 0.92 }],
    };
    expect(TimeSlotSuggestionPropsSchema.safeParse(oldProps).success).toBe(false);
  });
});
