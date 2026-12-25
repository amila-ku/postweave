// @vitest-environment node
// Node environment for the same reason as token-refresh.test.ts: ky's AbortSignal
// must come from the same realm as fetch, which jsdom breaks.
//
// These tests pin the frontend to the backend's real response envelopes
// (`{ data, meta }` with list endpoints returning `data: { items: [...] }`).
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import {
  type Channel,
  completeOAuthCallback,
  formatChannelNames,
  resolveChannelNames,
} from '@/hooks/use-channels';
import { fetchCalendar, fetchQueue, schedulePost } from '@/hooks/use-posts';

import { setTokenAccessor } from '../api';
import { uploadFile } from '../media-upload';
import { toPost, toPostList, variantsFromContent } from '../post-mapping';

const API = 'http://localhost:8000/api/v1';
const R2 = 'https://r2.example.com/upload';

vi.stubGlobal('window', new EventTarget());

const envelope = (data: unknown) => HttpResponse.json({ data, meta: {} });

const listItem = {
  post_id: 'p1',
  status: 'SCHEDULED',
  content: {
    _target_channel_ids: ['c1'],
    twitter: { text: '', media_asset_ids: [] },
    facebook: { text: 'Hello Facebook', media_asset_ids: ['m1'] },
  },
  scheduled_at_utc: '2026-12-26T09:00:00Z',
  user_timezone: 'Asia/Colombo',
  target_channel_ids: ['c1', 'c2'],
};

let lastRequest: { url: URL; method: string; body: unknown } | undefined;
const record = async (request: Request) => {
  const text = await request.text();
  lastRequest = {
    url: new URL(request.url),
    method: request.method,
    body: text ? JSON.parse(text) : undefined,
  };
};

const server = setupServer();

beforeAll(() => {
  setTokenAccessor(async () => 'token');
  server.listen({ onUnhandledRequest: 'error' });
});
afterEach(() => {
  server.resetHandlers();
  lastRequest = undefined;
});
afterAll(() => server.close());

describe('post mapping', () => {
  it('maps a list item, ignoring internal keys and empty variants for preview text', () => {
    const post = toPost(listItem as never);
    expect(post).toEqual({
      id: 'p1',
      status: 'SCHEDULED',
      scheduled_at: '2026-12-26T09:00:00Z',
      user_timezone: 'Asia/Colombo',
      content: 'Hello Facebook',
      variants: expect.arrayContaining([
        { platform: 'twitter', content: '', media_asset_ids: [] },
        { platform: 'facebook', content: 'Hello Facebook', media_asset_ids: ['m1'] },
      ]),
      platforms: expect.arrayContaining(['twitter', 'facebook']),
      target_channel_ids: ['c1', 'c2'],
    });
    expect(post.platforms).toHaveLength(2);
  });

  it('maps a full post with its metadata', () => {
    const post = toPost({
      id: 'p2',
      status: 'DRAFT',
      content: { instagram: { caption: 'Caption text' } },
      workspace_id: 'w1',
      target_channel_ids: ['c1'],
      scheduled_at_utc: null,
      user_timezone: null,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: null,
    });
    expect(post).toMatchObject({
      id: 'p2',
      content: 'Caption text',
      platforms: ['instagram'],
      workspace_id: 'w1',
      target_channel_ids: ['c1'],
      scheduled_at: null,
    });
  });

  it('defaults target channels to [] when the API omits them', () => {
    const older: Partial<typeof listItem> = { ...listItem };
    delete older.target_channel_ids;
    expect(toPost(older as never).target_channel_ids).toEqual([]);
  });

  it('tolerates empty or missing content and lists', () => {
    expect(variantsFromContent(null)).toEqual([]);
    expect(variantsFromContent({ _target_channel_ids: [] })).toEqual([]);
    expect(toPostList({ items: [] })).toEqual([]);
    expect(toPostList(undefined)).toEqual([]);
  });
});

describe('calendar and queue fetchers', () => {
  it('fetchCalendar unwraps { items } and never resolves undefined', async () => {
    server.use(
      http.get(`${API}/posts/calendar`, async ({ request }) => {
        await record(request);
        return envelope({ items: [listItem] });
      }),
    );
    const posts = await fetchCalendar('2026-12-01T00:00:00Z', '2026-12-31T23:59:59Z');
    expect(posts.map((p) => p.id)).toEqual(['p1']);
    expect(lastRequest?.url.searchParams.get('start')).toBe('2026-12-01T00:00:00Z');
    expect(lastRequest?.url.searchParams.get('end')).toBe('2026-12-31T23:59:59Z');
  });

  it('fetchCalendar returns [] for an empty calendar', async () => {
    server.use(http.get(`${API}/posts/calendar`, () => envelope({ items: [] })));
    await expect(fetchCalendar('a', 'b')).resolves.toEqual([]);
  });

  it('fetchQueue unwraps { items }', async () => {
    server.use(
      http.get(`${API}/posts/queue`, async ({ request }) => {
        await record(request);
        return envelope({ items: [listItem] });
      }),
    );
    const posts = await fetchQueue(25);
    expect(posts).toHaveLength(1);
    expect(posts[0]?.content).toBe('Hello Facebook');
    expect(lastRequest?.url.searchParams.get('limit')).toBe('25');
  });
});

describe('channel names', () => {
  const channel = (id: string, display_name: string | null, platform: Channel['platform']) =>
    ({ id, display_name, platform }) as Channel;
  const channels = [channel('c1', 'Acme Page', 'facebook'), channel('c2', null, 'twitter')];

  it('labels channels by name, falling back to the platform', () => {
    expect(resolveChannelNames(['c1', 'c2'], channels)).toEqual({
      names: ['Acme Page', 'X / Twitter'],
      missing: 0,
    });
  });

  it('counts channels that no longer exist', () => {
    const resolved = resolveChannelNames(['c1', 'gone', 'gone2'], channels);
    expect(resolved).toEqual({ names: ['Acme Page'], missing: 2 });
    expect(formatChannelNames(resolved)).toBe('Acme Page, 2 removed channels');
    expect(formatChannelNames(resolveChannelNames(['gone'], []))).toBe('1 removed channel');
    expect(formatChannelNames(resolveChannelNames([], channels))).toBe('');
  });

  it('reports nothing while the channel list is unavailable', () => {
    expect(resolveChannelNames(['c1', 'gone'], undefined)).toEqual({ names: [], missing: 0 });
  });
});

describe('schedulePost', () => {
  it('sends the time converted to UTC and keeps the user zone', async () => {
    server.use(
      http.post(`${API}/posts/p1/schedule`, async ({ request }) => {
        await record(request);
        return envelope({
          id: 'p1',
          status: 'SCHEDULED',
          scheduled_at_utc: '2026-12-28T04:30:00Z',
          user_timezone: 'Asia/Colombo',
          post_channel_ids: [],
        });
      }),
    );
    await schedulePost({
      id: 'p1',
      scheduled_at_utc: '2026-12-28T10:00:00+05:30',
      user_timezone: 'Asia/Colombo',
      target_channel_ids: ['c1'],
    });
    expect(lastRequest?.body).toEqual({
      scheduled_at_utc: '2026-12-28T04:30:00.000Z',
      user_timezone: 'Asia/Colombo',
      target_channel_ids: ['c1'],
    });
  });

  it('rejects an unparseable time without calling the API', async () => {
    await expect(schedulePost({ id: 'p1', scheduled_at_utc: 'tomorrow' })).rejects.toThrow(
      'Invalid scheduled time',
    );
  });
});

describe('completeOAuthCallback', () => {
  it('GETs the callback with code and state as query params', async () => {
    server.use(
      http.get(`${API}/channels/twitter/callback`, async ({ request }) => {
        await record(request);
        return envelope({ status: 'ok', platform: 'twitter', channel_id: 'ch1' });
      }),
    );
    const result = await completeOAuthCallback('twitter', 'the-code', 'the-state');
    expect(result.status).toBe('ok');
    expect(lastRequest?.method).toBe('GET');
    expect(lastRequest?.url.searchParams.get('code')).toBe('the-code');
    expect(lastRequest?.url.searchParams.get('state')).toBe('the-state');
  });

  it('throws when the backend answers 200 with status "error"', async () => {
    server.use(
      http.get(`${API}/channels/twitter/callback`, () =>
        envelope({ status: 'error', platform: 'twitter', error: 'state mismatch' }),
      ),
    );
    await expect(completeOAuthCallback('twitter', 'c', 's')).rejects.toThrow('state mismatch');
  });
});

describe('uploadFile', () => {
  it('sends content_type/size_bytes, uploads to R2 and confirms with a body', async () => {
    const confirmBodies: unknown[] = [];
    let uploadRequest: unknown;
    server.use(
      http.post(`${API}/media/upload-url`, async ({ request }) => {
        uploadRequest = await request.json();
        return envelope({ asset_id: 'a1', upload_url: R2, key: 'k', cdn_url: 'https://cdn/a1' });
      }),
      http.put(R2, () => new HttpResponse(null, { status: 200 })),
      http.post(`${API}/media/a1/confirm`, async ({ request }) => {
        confirmBodies.push(await request.json());
        return envelope({ id: 'a1', status: 'READY' });
      }),
    );
    const file = new File(['img'], 'pic.png', { type: 'image/png' });
    const asset = await uploadFile(file);
    expect(uploadRequest).toEqual({
      filename: 'pic.png',
      content_type: 'image/png',
      size_bytes: 3,
    });
    expect(confirmBodies).toEqual([{}]);
    expect(asset).toEqual({ id: 'a1', cdn_url: 'https://cdn/a1', mime_type: 'image/png' });
  });

  it('fails when the R2 upload fails, without confirming', async () => {
    let confirmed = false;
    server.use(
      http.post(`${API}/media/upload-url`, () =>
        envelope({ asset_id: 'a1', upload_url: R2, key: 'k', cdn_url: 'x' }),
      ),
      http.put(R2, () => new HttpResponse(null, { status: 403 })),
      http.post(`${API}/media/a1/confirm`, () => {
        confirmed = true;
        return envelope({});
      }),
    );
    await expect(uploadFile(new File(['x'], 'a.png', { type: 'image/png' }))).rejects.toThrow(
      'Upload failed (403)',
    );
    expect(confirmed).toBe(false);
  });
});
