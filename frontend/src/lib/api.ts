import ky, { type KyInstance } from 'ky';

/**
 * Shared ky HTTP client used by every TanStack Query hook.
 *
 * - Reads base URL from NEXT_PUBLIC_API_URL.
 * - Attaches the bearer token from the NextAuth session if available.
 * - Surfaces RFC 9457 ProblemDetail bodies as typed errors.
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

export const api: KyInstance = ky.create({
  prefixUrl: `${API_URL}/api/v1`,
  timeout: 30_000,
  hooks: {
    afterResponse: [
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
        const token = await _tokenAccessor();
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
