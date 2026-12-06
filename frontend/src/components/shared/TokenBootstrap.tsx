'use client';

import { useState } from 'react';

import { setTokenAccessor } from '@/lib/api';

/**
 * Wires the ky client's token accessor to the local access token store.
 *
 * Renders null. Mount this once near the top of every protected/auth subtree
 * (see `(app)/layout.tsx` and `(auth)/layout.tsx`) so that API requests carry
 * the bearer token without each hook needing to know where it lives.
 *
 * The accessor is installed synchronously during the first render via a
 * `useState` initialiser so requests fired in sibling effects already see
 * the bearer header on their first attempt.
 *
 * TODO: replace with httpOnly cookie session via NextAuth — for the foundation
 * we read the access token from localStorage under `postweave:access_token`.
 */
export function TokenBootstrap(): null {
  useState(() => {
    setTokenAccessor(async () => {
      if (typeof window === 'undefined') return null;
      return window.localStorage.getItem('postweave:access_token');
    });
    return null;
  });

  return null;
}
