import ky, { type KyInstance } from 'ky';

import { refreshAccessToken } from './auth-tokens';

/**
 * Shared ky HTTP client used by every TanStack Query hook.
 *
 * - Reads base URL from NEXT_PUBLIC_API_URL.
 * - Attaches the bearer token from the NextAuth session if available.
 * - Surfaces RFC 9457 ProblemDetail bodies as typed errors.
 * - Sends cookies (`credentials: 'include'`) so the API can set and read the
 *   HttpOnly refresh cookie (ADR-017).
 * - Gets an access token before the first call after a reload, and on a 401
 *   refreshes once and retries the request.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface ProblemDetail {
  type: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  [key: string]: unknown;
}

export class ApiError extends Error {
  readonly problem: ProblemDetail;
  readonly status: number;

  constructor(problem: ProblemDetail) {
    super(problem.detail || problem.title);
    this.name = 'ApiError';
    this.problem = problem;
    this.status = problem.status;
  }
}

/**
 * HTTP status of an error thrown by `api`. ky throws `HTTPError`, which keeps
 * the status on `error.response.status` (it has no `status` of its own).
 * Returns undefined for network errors and timeouts.
 */
export function getErrorStatus(error: unknown): number | undefined {
  if (error instanceof ApiError) return error.status;
  if (error && typeof error === 'object') {
    const e = error as { status?: unknown; response?: { status?: unknown } };
    if (typeof e.response?.status === 'number') return e.response.status;
    if (typeof e.status === 'number') return e.status;
  }
  return undefined;
}

let _tokenAccessor: () => Promise<string | null> = async () => null;

/**
 * Configure the access-token accessor used by the API client. Called by the
 * SessionProvider once NextAuth is set up.
 */
export function setTokenAccessor(fn: () => Promise<string | null>): void {
  _tokenAccessor = fn;
}

// Endpoints where a 401 means "bad credentials", not "access token expired".
const NO_REFRESH_PATHS = ['/auth/login', '/auth/signup', '/auth/refresh', '/auth/logout'];

function isAuthPath(request: Request): boolean {
  const path = new URL(request.url).pathname;
  return NO_REFRESH_PATHS.some((p) => path.endsWith(p));
}

function bearerToken(request: Request): string | null {
  const header = request.headers.get('Authorization');
  return header?.startsWith('Bearer ') ? header.slice('Bearer '.length) : null;
}

export const api: KyInstance = ky.create({
  prefixUrl: `${API_URL}/api/v1`,
  timeout: 30_000,
  credentials: 'include',
  hooks: {
    afterResponse: [
      // Must run first: the retried response then flows through the hooks below.
      async (request, _opts, response) => {
        if (response.status !== 401) return response;
        if (isAuthPath(request)) return response;
        const usedToken = bearerToken(request);
        // No token means beforeRequest already tried to refresh and failed.
        if (!usedToken) return response;

        const fresh = await refreshAccessToken(usedToken);
        if (!fresh) return response;

        // Retry once with plain ky (no hooks), so a second 401 can't loop.
        request.headers.set('Authorization', `Bearer ${fresh}`);
        return ky(request, {
          retry: 0,
          credentials: 'include',
          throwHttpErrors: false,
          timeout: 30_000,
        });
      },
      async (_req, _opts, response) => {
        const ct = response.headers.get('content-type') ?? '';
        if (!response.ok || !ct.includes('application/json')) return response;
        try {
          const body = (await response.clone().json()) as Record<string, unknown>;
          if ('data' in body) {
            return new Response(JSON.stringify(body['data']), {
              status: response.status,
              statusText: response.statusText,
              headers: response.headers,
            });
          }
        } catch {
          // non-JSON body — leave response untouched
        }
        return response;
      },
    ],
    beforeRequest: [
      async (request) => {
        let token = await _tokenAccessor();
        // After a reload the in-memory token is gone: get one from the refresh
        // cookie first instead of spending a request on a guaranteed 401.
        if (!token && !isAuthPath(request)) token = await refreshAccessToken(null);
        if (token) {
          request.headers.set('Authorization', `Bearer ${token}`);
        }
      },
    ],
    beforeError: [
      async (error) => {
        if (error.response) {
          try {
            const body = (await error.response.clone().json()) as ProblemDetail;
            // Attach the parsed ProblemDetail to ky's HTTPError so callers
            // can destructure it without losing the original error type.
            (error as Error & { problem?: ProblemDetail }).problem = body;
            error.message = body.detail || body.title || error.message;
          } catch {
            // body wasn't JSON — leave ky's HTTPError untouched
          }
        }
        return error;
      },
    ],
  },
});
