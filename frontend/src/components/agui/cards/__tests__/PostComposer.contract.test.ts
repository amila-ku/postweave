// @vitest-environment node
//
// Pins PostComposer to the props the backend's `render_post_composer` tool
// emits (backend/modules/compose/interface_adapters/tools/render_post_composer.py).
// The two drifted apart once (string draft, null time), so the card was
// rejected and never shown.
import { describe, expect, it } from 'vitest';

import { PostComposerPropsSchema } from '../PostComposer';

describe('PostComposer props contract', () => {
  it('accepts the props the backend render_post_composer tool emits', () => {
    const backendProps = {
      platforms: ['instagram', 'twitter'],
      draft: { instagram: 'Hello', twitter: 'Hello' },
      char_limits: { instagram: 2200, twitter: 280 },
      suggested_time: '2027-01-05T03:30:00+00:00',
    };
    expect(PostComposerPropsSchema.safeParse(backendProps).success).toBe(true);
  });

  it('accepts a null suggested_time', () => {
    const props = { platforms: ['instagram'], draft: { instagram: 'Hello' }, suggested_time: null };
    expect(PostComposerPropsSchema.safeParse(props).success).toBe(true);
  });

  it('rejects the old plain-string draft so a regression is caught', () => {
    const oldProps = { platforms: ['instagram'], draft: 'Hello' };
    expect(PostComposerPropsSchema.safeParse(oldProps).success).toBe(false);
  });
});
