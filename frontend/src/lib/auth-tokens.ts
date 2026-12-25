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
 * Logout in one tab is broadcast to the others (BroadcastChannel), which drop
 * their in-memory tokens and go to /login.
 *
 * Plain `fetch` on purpose: this module sits below the ky client in api.ts.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const REFRESH_LOCK = 'postweave:auth-refresh';

/** Fired on `window` when the session can't be renewed and the user must log in again. */
export const SESSION_EXPIRED_EVENT = 'postweave:session-expired';

// Pre-ADR-017 builds kept both tokens in localStorage under these keys.
const LEGACY_STORAGE_KEYS = ['postweave:access_token', 'postweave:refresh_token'];

const AUTH_CHANNEL = 'postweave:auth';

/**
 * Thrown when the session can't be checked right now (network error, 5xx):
 * the refresh cookie may still be valid, so the user must not be logged out.
 * Callers should fail the request and offer a retry.
 */
export class SessionUnavailableError extends Error {
  constructor(message = "Couldn't reach the server to restore your session.") {
    super(message);
    this.name = 'SessionUnavailableError';
  }
}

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

// ---- Cross-tab logout ---------------------------------------------------------

let authChannel: BroadcastChannel | null | undefined;

function getAuthChannel(): BroadcastChannel | null {
  if (authChannel !== undefined) return authChannel;
  if (!isBrowser() || typeof BroadcastChannel === 'undefined') return (authChannel = null);
  authChannel = new BroadcastChannel(AUTH_CHANNEL);
  authChannel.onmessage = (event: MessageEvent) => {
    if (event.data === 'logout') expireSession();
  };
  // Node (tests) keeps the process alive for open channels; browsers ignore this.
  (authChannel as BroadcastChannel & { unref?: () => void }).unref?.();
  return authChannel;
}

/** Start listening for logouts from other tabs. Call once at app start. */
export function listenForCrossTabLogout(): void {
  getAuthChannel();
}

/**
 * Call after the server confirmed logout: forget the token here and tell the
 * other tabs to drop theirs (otherwise they stay usable for up to 15 minutes).
 */
export function broadcastLogout(): void {
  clearTokens();
  getAuthChannel()?.postMessage('logout');
}

/**
 * Return a fresh access token, or `null` if the session can't be renewed.
 *
 * Pass the token that was just rejected (or `null` when there was none, e.g.
 * right after a reload). If the held token already differs from it, another
 * request refreshed first and that token is returned without an API call.
 *
 * - Refresh cookie rejected or missing (4xx): resolves `null`, token cleared
 *   and SESSION_EXPIRED_EVENT fires.
 * - Network error or 5xx: rejects with SessionUnavailableError and clears
 *   nothing, because the session may be fine.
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
    throw new SessionUnavailableError();
  }

  if (response.status >= 400 && response.status < 500) {
    expireSession();
    return null;
  }
  if (!response.ok) throw new SessionUnavailableError();

  let token: string | undefined;
  try {
    const body = (await response.json()) as { data?: StoredTokens } & Partial<StoredTokens>;
    token = (body.data ?? body).access_token;
  } catch {
    // fall through
  }
  if (!token) throw new SessionUnavailableError('The server sent an unexpected refresh response.');
  storeTokens({ access_token: token });
  return token;
}

/** Test hook: reset module state between tests. */
export function __resetAuthStateForTests(): void {
  accessToken = null;
  inflight = null;
}
