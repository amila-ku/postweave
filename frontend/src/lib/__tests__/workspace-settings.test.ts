// @vitest-environment node
// Same setup as response-shapes.test.ts: msw in node, real `{ data, meta }` envelopes.
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import {
  changedWorkspaceFields,
  fetchCurrentWorkspace,
  updateCurrentWorkspace,
} from '@/hooks/use-workspace';

import { setTokenAccessor } from '../api';

const API = 'http://localhost:8000/api/v1';

vi.stubGlobal('window', new EventTarget());

const workspace = {
  id: 'w1',
  name: 'My Workspace',
  slug: 'my-workspace',
  owner_id: 'u1',
  default_timezone: 'UTC',
  created_at: '2026-12-01T00:00:00Z',
  role: 'OWNER',
};

const server = setupServer();
beforeAll(() => {
  setTokenAccessor(async () => 'token');
  server.listen({ onUnhandledRequest: 'error' });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe('workspace settings API', () => {
  it('loads the current workspace from the envelope', async () => {
    server.use(
      http.get(`${API}/workspaces/current`, () => HttpResponse.json({ data: workspace, meta: {} })),
    );
    await expect(fetchCurrentWorkspace()).resolves.toEqual(workspace);
  });

  it('PATCHes only the given fields and returns the saved workspace', async () => {
    let body: unknown;
    server.use(
      http.patch(`${API}/workspaces/current`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          data: { ...workspace, name: 'Acme', default_timezone: 'Asia/Colombo' },
          meta: {},
        });
      }),
    );
    const saved = await updateCurrentWorkspace({ name: 'Acme', default_timezone: 'Asia/Colombo' });
    expect(body).toEqual({ name: 'Acme', default_timezone: 'Asia/Colombo' });
    expect(saved.default_timezone).toBe('Asia/Colombo');
  });

  it("surfaces the API's reason when a save is refused", async () => {
    server.use(
      http.patch(`${API}/workspaces/current`, () =>
        HttpResponse.json(
          {
            type: 'https://postweave.dev/errors/only-owner-can-update',
            title: 'Only the workspace owner can change its settings',
            status: 403,
            detail: 'Only the workspace owner can change its settings',
          },
          { status: 403, headers: { 'Content-Type': 'application/problem+json' } },
        ),
      ),
    );
    // The page shows `error.message`, which carries the problem's detail.
    await expect(updateCurrentWorkspace({ name: 'x' })).rejects.toThrow(
      'Only the workspace owner can change its settings',
    );
  });
});

describe('changedWorkspaceFields', () => {
  const loaded = { name: 'My Workspace', default_timezone: 'UTC' };

  it('returns only the name when only the name changed', () => {
    expect(changedWorkspaceFields(loaded, { name: 'Acme', default_timezone: 'UTC' })).toEqual({
      name: 'Acme',
    });
  });

  it('returns only the timezone when only the timezone changed', () => {
    expect(
      changedWorkspaceFields(loaded, { name: 'My Workspace', default_timezone: 'Asia/Colombo' }),
    ).toEqual({ default_timezone: 'Asia/Colombo' });
  });

  it('returns nothing when nothing changed', () => {
    expect(changedWorkspaceFields(loaded, { ...loaded })).toEqual({});
  });
});
