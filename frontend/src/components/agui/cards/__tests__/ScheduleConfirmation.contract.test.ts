// @vitest-environment node
//
// Pins ScheduleConfirmation to the props the backend's `schedule_post` tool
// emits (backend/modules/compose/interface_adapters/tools/schedule_post.py).
// The two drifted apart once, so the card was rejected and never shown.
import { describe, expect, it } from 'vitest';

import { ScheduleConfirmationPropsSchema } from '../ScheduleConfirmation';

describe('ScheduleConfirmation props contract', () => {
  it('accepts the props the backend schedule_post tool emits', () => {
    const backendProps = {
      post_id: '0194b2a0-7c3e-7d1a-9f00-1234567890ab',
      scheduled_at: '2027-01-05T03:30:00+00:00',
      platforms: ['instagram', 'twitter'],
    };
    expect(ScheduleConfirmationPropsSchema.safeParse(backendProps).success).toBe(true);
  });

  it('rejects the old shape so a regression is caught', () => {
    const oldProps = {
      post_ids: ['abc'],
      scheduled_at_utc: '2027-01-05T03:30:00+00:00',
      platforms: ['twitter'],
    };
    expect(ScheduleConfirmationPropsSchema.safeParse(oldProps).success).toBe(false);
  });
});
