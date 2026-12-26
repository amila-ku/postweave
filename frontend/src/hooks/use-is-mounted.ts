'use client';

import { useEffect, useRef, type RefObject } from 'react';

/**
 * Returns a ref whose `current` is `true` while the component is on screen.
 *
 * Use it to drop async results after the user has navigated away. Prefer it
 * to a per-effect `cancelled` flag in effects that run once behind a ref
 * guard: under React's dev double mount the first run is cancelled on
 * unmount, the second is skipped by the guard, and the result is lost.
 */
export function useIsMounted(): RefObject<boolean> {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  return mounted;
}
