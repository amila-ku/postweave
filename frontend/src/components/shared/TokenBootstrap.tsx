'use client';

import { useState } from 'react';

import { setTokenAccessor } from '@/lib/api';
import { getAccessToken, listenForCrossTabLogout, purgeLegacyTokens } from '@/lib/auth-tokens';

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
 * The access token is held in memory and the refresh token is an HttpOnly
 * cookie (ADR-017); see lib/auth-tokens.ts. Also purges tokens that older
 * builds left in localStorage, and listens for logouts from other tabs.
 */
export function TokenBootstrap(): null {
  useState(() => {
    purgeLegacyTokens();
    listenForCrossTabLogout();
    setTokenAccessor(async () => getAccessToken());
    return null;
  });

  return null;
}
