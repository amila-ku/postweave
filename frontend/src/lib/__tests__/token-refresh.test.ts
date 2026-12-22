// @vitest-environment node
// Node environment: ky's AbortSignal must come from the same realm as fetch,
// which jsdom breaks. `window` is stubbed below with just what the code uses.
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { api, setTokenAccessor } from '../api';
import {
  __resetRefreshStateForTests,
  ACCESS_TOKEN_KEY,
  getAccessToken,
  getRefreshToken,
  REFRESH_TOKEN_KEY,
  refreshAccessToken,
  SESSION_EXPIRED_EVENT,
} from '../auth-tokens';

const API = 'http://localhost:8000/api/v1';

// ---- Fake browser storage + events -------------------------------------------

class MemoryStorage {
  private store = new Map<string, string>();
  getItem(k: string): string | null {
    return this.store.get(k) ?? null;
  }
  setItem(k: string, v: string): void {
    this.store.set(k, v);
  }
  removeItem(k: string): void {
    this.store.delete(k);
  }
}

const fakeWindow = Object.assign(new EventTarget(), { localStorage: new MemoryStorage() });
vi.stubGlobal('window', fakeWindow);

function seed(access: string | null, refresh: string | null): void {
  fakeWindow.localStorage = new MemoryStorage();
  if (access) fakeWindow.localStorage.setItem(ACCESS_TOKEN_KEY, access);
  if (refresh) fakeWindow.localStorage.setItem(REFRESH_TOKEN_KEY, refresh);
}

// ---- Fake backend -------------------------------------------------------------

/** Access tokens the fake backend currently accepts. */
let validAccess = new Set<string>();
let refreshCalls = 0;
let refreshHandler: (refreshToken: string) => Response;

function rotatingRefresh(): (refreshToken: string) => Response {
  return (rt) => {
    const n = refreshCalls;
    validAccess = new Set([`access-${n}`]);
    return HttpResponse.json({
      data: { workspace_id: 'ws-1', access_token: `access-${n}`, refresh_token: `${rt}-r${n}` },
      meta: {},
    });
  };
}

const server = setupServer(
  http.post(`${API}/auth/refresh`, async ({ request }) => {
    refreshCalls += 1;
    const { refresh_token } = (await request.json()) as { refresh_token: string };
    return refreshHandler(refresh_token);
  }),
  http.get(`${API}/auth/me`, ({ request }) => {
    const token = request.headers.get('Authorization')?.replace('Bearer ', '') ?? '';
    if (!validAccess.has(token)) {
      return HttpResponse.json({ title: 'Access token expired', status: 401 }, { status: 401 });
    }
    return HttpResponse.json({ data: { id: 'u1', email: 'a@b.c' }, meta: {} });
  }),
  http.post(`${API}/posts`, async ({ request }) => {
    const token = request.headers.get('Authorization')?.replace('Bearer ', '') ?? '';
    if (!validAccess.has(token)) return HttpResponse.json({ status: 401 }, { status: 401 });
    return HttpResponse.json({ data: { echoed: await request.json() }, meta: {} }, { status: 201 });
  }),
  http.post(`${API}/auth/login`, () =>
    HttpResponse.json({ title: 'Invalid credentials', status: 401 }, { status: 401 }),
  ),
);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterAll(() => server.close());
beforeEach(() => {
  __resetRefreshStateForTests();
  refreshCalls = 0;
  validAccess = new Set();
  refreshHandler = rotatingRefresh();
  setTokenAccessor(async () => getAccessToken());
});
afterEach(() => server.resetHandlers());

// ---- Tests --------------------------------------------------------------------

describe('api client token refresh', () => {
  it('passes through when the access token is still valid', async () => {
    seed('good', 'rt');
    validAccess = new Set(['good']);

    await expect(api.get('auth/me').json()).resolves.toEqual({ id: 'u1', email: 'a@b.c' });
    expect(refreshCalls).toBe(0);
  });

  it('refreshes on 401, stores the rotated tokens and retries the request', async () => {
    seed('expired', 'rt');

    await expect(api.get('auth/me').json()).resolves.toEqual({ id: 'u1', email: 'a@b.c' });
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBe('access-1');
    expect(getRefreshToken()).toBe('rt-r1');
  });

  it('replays the request body on retry', async () => {
    seed('expired', 'rt');

    const result = await api.post('posts', { json: { content: 'hello' } }).json();
    expect(result).toEqual({ echoed: { content: 'hello' } });
  });

  it('shares one refresh between concurrent 401s', async () => {
    seed('expired', 'rt');

    const results = await Promise.all([
      api.get('auth/me').json(),
      api.get('auth/me').json(),
      api.post('posts', { json: { n: 1 } }).json(),
    ]);

    expect(results).toHaveLength(3);
    expect(refreshCalls).toBe(1);
  });

  it('expires the session when the refresh token is rejected', async () => {
    seed('expired', 'revoked');
    refreshHandler = () =>
      HttpResponse.json({ title: 'Refresh token revoked', status: 401 }, { status: 401 });
    const onExpired = vi.fn();
    fakeWindow.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });

    expect(onExpired).toHaveBeenCalledOnce();
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    fakeWindow.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  });

  it('keeps the tokens when the refresh endpoint has a server error', async () => {
    seed('expired', 'rt');
    refreshHandler = () => HttpResponse.json({ status: 503 }, { status: 503 });

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });
    expect(getAccessToken()).toBe('expired');
    expect(getRefreshToken()).toBe('rt');
  });

  it('does not loop when the retried request is also rejected', async () => {
    seed('expired', 'rt');
    refreshHandler = () =>
      HttpResponse.json({ data: { access_token: 'still-bad', refresh_token: 'rt2' } });

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });
    expect(refreshCalls).toBe(1);
  });

  it('never refreshes for a failed login', async () => {
    seed('whatever', 'rt');

    await expect(
      api.post('auth/login', { json: { email: 'a@b.c', password: 'x' } }).json(),
    ).rejects.toMatchObject({ response: { status: 401 } });
    expect(refreshCalls).toBe(0);
  });

  it('does not refresh anonymous requests', async () => {
    seed(null, 'rt');

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });
    expect(refreshCalls).toBe(0);
  });
});

describe('refreshAccessToken', () => {
  it('reuses a token another request or tab already refreshed', async () => {
    seed('newer', 'rt');

    await expect(refreshAccessToken('older')).resolves.toBe('newer');
    expect(refreshCalls).toBe(0);
  });

  it('expires the session when there is no refresh token', async () => {
    seed('expired', null);
    const onExpired = vi.fn();
    fakeWindow.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

    await expect(refreshAccessToken('expired')).resolves.toBeNull();
    expect(onExpired).toHaveBeenCalledOnce();
    expect(refreshCalls).toBe(0);
    fakeWindow.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  });
});
