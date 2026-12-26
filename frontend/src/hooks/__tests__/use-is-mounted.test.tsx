import { renderHook } from '@testing-library/react';
import { StrictMode, type ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { useIsMounted } from '../use-is-mounted';

describe('useIsMounted', () => {
  it('is true while mounted and false after unmount', () => {
    const { result, unmount } = renderHook(() => useIsMounted());
    expect(result.current.current).toBe(true);
    unmount();
    expect(result.current.current).toBe(false);
  });

  it("stays true after React's dev double mount", () => {
    const wrapper = ({ children }: { children: ReactNode }) => <StrictMode>{children}</StrictMode>;
    const { result } = renderHook(() => useIsMounted(), { wrapper });
    expect(result.current.current).toBe(true);
  });
});
