import { describe, expect, it } from 'vitest';

import { PostComposerPropsSchema } from '../PostComposer';

describe('PostComposerPropsSchema', () => {
  it('accepts the props the backend render_post_composer tool emits', () => {
    const result = PostComposerPropsSchema.safeParse({
      platforms: ['instagram'],
      draft: { instagram: 'Hello' },
      char_limits: { instagram: 2200 },
    });
    expect(result.success).toBe(true);
  });

  it('accepts a null suggested_time', () => {
    const result = PostComposerPropsSchema.safeParse({
      platforms: ['instagram'],
      draft: { instagram: 'Hello' },
      suggested_time: null,
    });
    expect(result.success).toBe(true);
  });

  it('still rejects a plain-string draft', () => {
    const result = PostComposerPropsSchema.safeParse({
      platforms: ['instagram'],
      draft: 'Hello',
    });
    expect(result.success).toBe(false);
  });
});
