/**
 * Access/refresh token storage and refresh-token rotation.
 *
 * Tokens live in localStorage for now (see TokenBootstrap.tsx for the planned
 * move to httpOnly cookies). The access token expires after 15 minutes; when
 * an API call gets a 401, callers ask `refreshAccessToken()` for a new one.
 *
 * The backend rotates refresh tokens: each `POST /auth/refresh` revokes the
 * token it was given. So concurrent refreshes would invalidate each other.
 * `refreshAccessToken()` therefore runs at most one refresh at a time, and
 * skips refreshing when the stored access token has already changed (another
 * request or another tab refreshed first).
 *
 * Plain `fetch` on purpose: this module sits below the ky client in api.ts.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export const ACCESS_TOKEN_KEY = 'postweave:access_token';
export const REFRESH_TOKEN_KEY = 'postweave:refresh_token';

/** Fired on `window` when the session can't be renewed and the user must log in again. */
export const SESSION_EXPIRED_EVENT = 'postweave:session-expired';

export interface StoredTokens {
  access_token: string;
  refresh_token?: string;
}

export function getAccessToken(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function storeTokens(tokens: StoredTokens): void {
  if (typeof window === 'undefined') return;
  window.localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  if (tokens.refresh_token) {
    window.localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
  }
}

export function clearTokens(): void {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
}

function expireSession(): void {
  clearTokens();
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
}

let inflight: Promise<string | null> | null = null;

/**
 * Return a fresh access token after `failedToken` was rejected with a 401,
 * or `null` if the session can't be renewed.
 *
 * - If the stored access token already differs from `failedToken`, someone
 *   else refreshed: return the stored one without calling the API.
 * - Concurrent callers share one in-flight refresh.
 * - If the refresh token is rejected (expired, revoked, missing), tokens are
 *   cleared and SESSION_EXPIRED_EVENT fires.
 * - On a network error or 5xx, tokens are kept (the session may still be
 *   valid) and `null` is returned so the original 401 surfaces.
 */
export function refreshAccessToken(failedToken: string | null): Promise<string | null> {
  const current = getAccessToken();
  if (current && current !== failedToken) return Promise.resolve(current);
  if (!inflight) {
    inflight = doRefresh().finally(() => {
      inflight = null;
    });
  }
  return inflight;
}

async function doRefresh(): Promise<string | null> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) {
    expireSession();
    return null;
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
  } catch {
    return null;
  }

  if (!response.ok) {
    // Another tab may have rotated the token while this request was in
    // flight; if so, its new tokens are already stored.
    if (getRefreshToken() !== refreshToken) return getAccessToken();
    if (response.status >= 400 && response.status < 500) expireSession();
    return null;
  }

  try {
    const body = (await response.json()) as {
      data?: StoredTokens;
    } & Partial<StoredTokens>;
    const tokens = body.data ?? body;
    if (!tokens.access_token) return null;
    storeTokens({
      access_token: tokens.access_token,
      refresh_token: tokens.refresh_token,
    });
    return tokens.access_token;
  } catch {
    return null;
  }
}

/** Test hook: forget any in-flight refresh. */
export function __resetRefreshStateForTests(): void {
  inflight = null;
}
