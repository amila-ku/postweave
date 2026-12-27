// @vitest-environment node
//
// The composer sends `scheduled_at` only when its own time field changed.
// Otherwise a text edit would resend the card's stale time and overwrite a
// time slot picked in the TimeSlotSuggestion card (the backend keeps its
// stored time when the key is absent).
import { describe, expect, it } from 'vitest';

import { composerEventPayload } from '../PostComposer';

describe('composerEventPayload', () => {
  const drafts = { instagram: 'Hello' };

  it('leaves the time out when the field did not change', () => {
    expect(composerEventPayload(drafts, '2027-01-05T09:00', '2027-01-05T09:00')).toEqual({
      drafts,
    });
    expect(composerEventPayload(drafts, '', '')).toEqual({ drafts });
  });

  it('sends a changed time', () => {
    expect(composerEventPayload(drafts, '2027-01-05T10:00', '2027-01-05T09:00')).toEqual({
      drafts,
      scheduled_at: '2027-01-05T10:00',
    });
  });

  it('sends null when the user clears the time', () => {
    expect(composerEventPayload(drafts, '', '2027-01-05T09:00')).toEqual({
      drafts,
      scheduled_at: null,
    });
  });
});
