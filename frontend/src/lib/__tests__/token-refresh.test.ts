// @vitest-environment node
// Node environment: ky's AbortSignal must come from the same realm as fetch,
// which jsdom breaks. `window`/`navigator` are stubbed with just what the code uses.
//
// Node's fetch has no cookie jar, so the fake backend models the HttpOnly
// refresh cookie as server-side state (`session`) and the tests check that
// every auth call is sent with `credentials: 'include'`.
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { api, setTokenAccessor } from '../api';
import {
  __resetAuthStateForTests,
  broadcastLogout,
  getAccessToken,
  listenForCrossTabLogout,
  purgeLegacyTokens,
  refreshAccessToken,
  SESSION_EXPIRED_EVENT,
  SessionUnavailableError,
  storeTokens,
} from '../auth-tokens';

const API = 'http://localhost:8000/api/v1';

// ---- Fake browser ---------------------------------------------------------------

class MemoryStorage {
  store = new Map<string, string>();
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
const lockRequest = vi.fn((_name: string, fn: () => Promise<unknown>) => fn());
vi.stubGlobal('window', fakeWindow);
vi.stubGlobal('navigator', { locks: { request: lockRequest } });

// ---- Fake backend -----------------------------------------------------------------

/** Whether the browser holds a valid refresh cookie. */
let session: 'valid' | 'revoked' | 'server-error' = 'valid';
let validAccess = new Set<string>();
let refreshCalls = 0;
let refreshBodies: string[] = [];
let refreshCredentials: RequestCredentials[] = [];
let meCalls = 0;

const authed = (request: Request): boolean =>
  validAccess.has(request.headers.get('Authorization')?.replace('Bearer ', '') ?? '');

const server = setupServer(
  http.post(`${API}/auth/refresh`, async ({ request }) => {
    refreshCalls += 1;
    refreshBodies.push(await request.text());
    refreshCredentials.push(request.credentials);
    if (request.headers.get('Content-Type') !== 'application/json') {
      return HttpResponse.json({ status: 415 }, { status: 415 });
    }
    if (session === 'server-error') return HttpResponse.json({ status: 503 }, { status: 503 });
    if (session === 'revoked') {
      return HttpResponse.json({ title: 'Refresh token revoked', status: 401 }, { status: 401 });
    }
    const token = `access-${refreshCalls}`;
    validAccess = new Set([token]);
    return HttpResponse.json({ data: { workspace_id: 'ws-1', access_token: token }, meta: {} });
  }),
  http.get(`${API}/auth/me`, ({ request }) => {
    meCalls += 1;
    if (!authed(request)) return HttpResponse.json({ status: 401 }, { status: 401 });
    return HttpResponse.json({ data: { id: 'u1' }, meta: {} });
  }),
  http.post(`${API}/posts`, async ({ request }) => {
    if (!authed(request)) return HttpResponse.json({ status: 401 }, { status: 401 });
    return HttpResponse.json({ data: { echoed: await request.json() } }, { status: 201 });
  }),
  http.post(`${API}/auth/login`, ({ request }) =>
    HttpResponse.json(
      { title: 'Invalid credentials', status: 401, credentials: request.credentials },
      { status: 401 },
    ),
  ),
  http.post(`${API}/auth/logout`, () => new HttpResponse(null, { status: 204 })),
);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterAll(() => server.close());
beforeEach(() => {
  __resetAuthStateForTests();
  fakeWindow.localStorage = new MemoryStorage();
  session = 'valid';
  validAccess = new Set();
  refreshCalls = 0;
  refreshBodies = [];
  refreshCredentials = [];
  meCalls = 0;
  lockRequest.mockClear();
  setTokenAccessor(async () => getAccessToken());
});
afterEach(() => server.resetHandlers());

const holdToken = (token: string): void => storeTokens({ access_token: token });

// ---- Tests ------------------------------------------------------------------------

describe('api client with an in-memory access token', () => {
  it('uses the held token without refreshing', async () => {
    holdToken('good');
    validAccess = new Set(['good']);

    await expect(api.get('auth/me').json()).resolves.toEqual({ id: 'u1' });
    expect(refreshCalls).toBe(0);
  });

  it('after a reload, gets a token from the refresh cookie before the first call', async () => {
    // Memory is empty, as after a page reload.
    await expect(api.get('auth/me').json()).resolves.toEqual({ id: 'u1' });

    expect(refreshCalls).toBe(1);
    expect(meCalls).toBe(1); // no wasted 401 round trip
    expect(getAccessToken()).toBe('access-1');
  });

  it('sends refresh as JSON {} with credentials, never a token in the body', async () => {
    await refreshAccessToken(null);

    expect(refreshBodies).toEqual(['{}']);
    expect(refreshCredentials).toEqual(['include']);
  });

  it('refreshes on 401 and retries the request with its body', async () => {
    holdToken('expired');

    const result = await api.post('posts', { json: { content: 'hello' } }).json();

    expect(result).toEqual({ echoed: { content: 'hello' } });
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBe('access-1');
  });

  it('shares one refresh between concurrent requests', async () => {
    holdToken('expired');

    await Promise.all([
      api.get('auth/me').json(),
      api.get('auth/me').json(),
      api.post('posts', { json: { n: 1 } }).json(),
    ]);

    expect(refreshCalls).toBe(1);
  });

  it('takes the cross-tab lock for each refresh', async () => {
    await refreshAccessToken(null);

    expect(lockRequest).toHaveBeenCalledOnce();
    expect(lockRequest.mock.calls[0]?.[0]).toBe('postweave:auth-refresh');
  });

  it('expires the session when the refresh cookie is rejected', async () => {
    holdToken('expired');
    session = 'revoked';
    const onExpired = vi.fn();
    fakeWindow.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });

    expect(onExpired).toHaveBeenCalledOnce();
    expect(getAccessToken()).toBeNull();
    fakeWindow.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  });

  it('after a reload with no valid cookie, fails once without looping', async () => {
    session = 'revoked';

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });
    expect(refreshCalls).toBe(1);
  });

  it('a refresh server error fails the request as "unavailable", keeping the session', async () => {
    holdToken('expired');
    session = 'server-error';
    const onExpired = vi.fn();
    fakeWindow.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

    await expect(api.get('auth/me').json()).rejects.toBeInstanceOf(SessionUnavailableError);

    expect(getAccessToken()).toBe('expired');
    expect(onExpired).not.toHaveBeenCalled();
    fakeWindow.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  });

  it('after a reload, a refresh server error sends no unauthenticated request', async () => {
    session = 'server-error';

    await expect(api.get('auth/me').json()).rejects.toBeInstanceOf(SessionUnavailableError);
    expect(meCalls).toBe(0); // a tokenless /me would 401 and log the user out
  });

  it('a network error during refresh is "unavailable", not a logout', async () => {
    server.use(http.post(`${API}/auth/refresh`, () => HttpResponse.error()));

    await expect(refreshAccessToken(null)).rejects.toBeInstanceOf(SessionUnavailableError);
  });

  it('does not loop when the retried request is also rejected', async () => {
    holdToken('expired');
    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshCalls += 1;
        return HttpResponse.json({ data: { access_token: 'still-bad' } });
      }),
    );

    await expect(api.get('auth/me').json()).rejects.toMatchObject({ response: { status: 401 } });
    expect(refreshCalls).toBe(1);
  });

  it('never refreshes around login, and sends login with credentials', async () => {
    const err = await api
      .post('auth/login', { json: { email: 'a@b.c', password: 'x' } })
      .json()
      .catch((e: { response: Response }) => e.response.json());

    expect(err).toMatchObject({ status: 401, credentials: 'include' });
    expect(refreshCalls).toBe(0);
  });

  it('logout does not trigger a refresh', async () => {
    await api.post('auth/logout', { json: {} });
    expect(refreshCalls).toBe(0);
  });
});

describe('token storage', () => {
  it('reuses a token another request already refreshed', async () => {
    holdToken('newer');

    await expect(refreshAccessToken('older')).resolves.toBe('newer');
    expect(refreshCalls).toBe(0);
  });

  it('purges tokens older builds left in localStorage', () => {
    fakeWindow.localStorage.setItem('postweave:access_token', 'old-access');
    fakeWindow.localStorage.setItem('postweave:refresh_token', 'old-refresh');
    fakeWindow.localStorage.setItem('unrelated', 'keep');

    purgeLegacyTokens();

    expect(fakeWindow.localStorage.getItem('postweave:access_token')).toBeNull();
    expect(fakeWindow.localStorage.getItem('postweave:refresh_token')).toBeNull();
    expect(fakeWindow.localStorage.getItem('unrelated')).toBe('keep');
  });

  it('never writes tokens to localStorage', async () => {
    holdToken('some-token');
    await refreshAccessToken(null);

    expect([...fakeWindow.localStorage.store.keys()]).toEqual([]);
  });
});

describe('cross-tab logout', () => {
  const otherTab = new BroadcastChannel('postweave:auth');
  afterAll(() => otherTab.close());

  it("drops this tab's token when another tab logs out", async () => {
    listenForCrossTabLogout();
    holdToken('still-valid');
    const expired = new Promise<void>((resolve) =>
      fakeWindow.addEventListener(SESSION_EXPIRED_EVENT, () => resolve(), { once: true }),
    );

    otherTab.postMessage('logout');
    await expired;

    expect(getAccessToken()).toBeNull();
  });

  it('tells other tabs after this tab logs out', async () => {
    holdToken('mine');
    const received = new Promise<unknown>((resolve) => {
      otherTab.onmessage = (event) => resolve(event.data);
    });

    broadcastLogout();

    await expect(received).resolves.toBe('logout');
    expect(getAccessToken()).toBeNull();
  });
});
