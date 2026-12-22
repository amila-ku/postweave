/**
 * Access-token holder and refresh-token rotation (ADR-017).
 *
 * - The access token (15 min) lives only in this module's memory. It is never
 *   written to localStorage, so a script injected into the page can't lift a
 *   long-lived credential from storage.
 * - The refresh token (7 days) is an HttpOnly cookie set by the API. This code
 *   never sees it; `credentials: 'include'` makes the browser send it to
 *   `/api/v1/auth/*`.
 * - After a reload the memory is empty, so the first API call gets a new
 *   access token from `refreshAccessToken()`.
 *
 * The backend rotates refresh tokens (each refresh revokes the cookie it was
 * sent). Refreshes are therefore serialised: one in-flight refresh per tab,
 * and across tabs (which share the cookie) via the Web Locks API, so two tabs
 * never present the same cookie and revoke each other's session.
 *
 * Plain `fetch` on purpose: this module sits below the ky client in api.ts.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const REFRESH_LOCK = 'postweave:auth-refresh';

/** Fired on `window` when the session can't be renewed and the user must log in again. */
export const SESSION_EXPIRED_EVENT = 'postweave:session-expired';

// Pre-ADR-017 builds kept both tokens in localStorage under these keys.
const LEGACY_STORAGE_KEYS = ['postweave:access_token', 'postweave:refresh_token'];

let accessToken: string | null = null;
let inflight: Promise<string | null> | null = null;

const isBrowser = (): boolean => typeof window !== 'undefined';

export interface StoredTokens {
  access_token: string;
}

export function getAccessToken(): string | null {
  return isBrowser() ? accessToken : null;
}

/** Keep the access token from a login/signup/refresh response (memory only). */
export function storeTokens(tokens: StoredTokens): void {
  if (!isBrowser()) return; // never hold a user's token in shared server memory
  accessToken = tokens.access_token;
}

/** Forget the access token. The refresh cookie is cleared by `POST /auth/logout`. */
export function clearTokens(): void {
  accessToken = null;
}

/** Remove tokens that older builds left in localStorage. Safe to call repeatedly. */
export function purgeLegacyTokens(): void {
  if (!isBrowser()) return;
  try {
    for (const key of LEGACY_STORAGE_KEYS) window.localStorage.removeItem(key);
  } catch {
    // storage unavailable (privacy mode): nothing to purge
  }
}

function expireSession(): void {
  clearTokens();
  if (isBrowser()) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}

/**
 * Return a fresh access token, or `null` if the session can't be renewed.
 *
 * Pass the token that was just rejected (or `null` when there was none, e.g.
 * right after a reload). If the held token already differs from it, another
 * request refreshed first and that token is returned without an API call.
 *
 * - Refresh cookie rejected or missing (4xx): token cleared and
 *   SESSION_EXPIRED_EVENT fires.
 * - Network error or 5xx: `null`, nothing cleared (the session may be fine).
 */
export function refreshAccessToken(failedToken: string | null): Promise<string | null> {
  if (accessToken && accessToken !== failedToken) return Promise.resolve(accessToken);
  if (!inflight) {
    inflight = withCrossTabLock(doRefresh).finally(() => {
      inflight = null;
    });
  }
  return inflight;
}

function withCrossTabLock<T>(fn: () => Promise<T>): Promise<T> {
  const locks = isBrowser() ? navigator.locks : undefined;
  return locks ? locks.request(REFRESH_LOCK, fn) : fn();
}

async function doRefresh(): Promise<string | null> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/v1/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
  } catch {
    return null;
  }

  if (!response.ok) {
    if (response.status >= 400 && response.status < 500) expireSession();
    return null;
  }

  try {
    const body = (await response.json()) as { data?: StoredTokens } & Partial<StoredTokens>;
    const token = (body.data ?? body).access_token;
    if (!token) return null;
    storeTokens({ access_token: token });
    return token;
  } catch {
    return null;
  }
}

/** Test hook: reset module state between tests. */
export function __resetAuthStateForTests(): void {
  accessToken = null;
  inflight = null;
}
