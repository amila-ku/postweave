// Component tests for the per-platform connect page.
//
// The real useConnectChannel/useMutation run inside <StrictMode>: callbacks
// passed to mutate() are dropped after React's dev double mount, which is
// the bug these tests guard against. Only `@/lib/api` is faked.
import '@testing-library/jest-dom/vitest';
import { cleanup, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithQuery } from '@/test-utils/render-with-query';

import ConnectChannelPage from '../page';

const fake = vi.hoisted(() => ({
  platform: 'instagram',
  posts: [] as string[],
  reply: null as null | (() => Promise<unknown>),
}));

vi.mock('next/navigation', () => ({
  useParams: () => ({ platform: fake.platform }),
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock('@/lib/api', () => ({
  ApiError: class ApiError extends Error {
    readonly problem: {
      type: string;
      title: string;
      status: number;
      detail?: string;
    };
    constructor(problem: { type: string; title: string; status: number; detail?: string }) {
      super(problem.detail || problem.title);
      this.problem = problem;
    }
  },
  api: {
    post: (path: string) => ({
      json: () => {
        fake.posts.push(path);
        return fake.reply!();
      },
    }),
  },
}));

const realLocation = window.location;
let assignedHref: string | null = null;

function renderPage() {
  return renderWithQuery(
    <StrictMode>
      <ConnectChannelPage />
    </StrictMode>,
  );
}

describe('ConnectChannelPage', () => {
  beforeEach(() => {
    fake.platform = 'instagram';
    fake.posts = [];
    // Resolve on a later tick, after StrictMode's unmount/remount.
    fake.reply = () =>
      new Promise((resolve) =>
        setTimeout(() => resolve({ authorize_url: 'https://auth.example/start' }), 0),
      );
    assignedHref = null;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: {
        ...realLocation,
        set href(value: string) {
          assignedHref = value;
        },
      },
    });
  });

  afterEach(() => {
    cleanup();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: realLocation,
    });
  });

  it('starts the connect once and redirects to the authorize URL', async () => {
    renderPage();

    await waitFor(() => expect(assignedHref).toBe('https://auth.example/start'));
    expect(fake.posts).toEqual(['channels/instagram/connect']);
  });

  it('shows the API error when the connect fails', async () => {
    const { ApiError } = await import('@/lib/api');
    fake.reply = () =>
      new Promise((_, reject) =>
        setTimeout(
          () =>
            reject(
              new ApiError({
                type: 'about:blank',
                title: 'Connect failed',
                status: 502,
                detail: 'Provider is down',
              }),
            ),
          0,
        ),
      );
    renderPage();

    expect(await screen.findByText('Provider is down')).toBeInTheDocument();
    expect(assignedHref).toBeNull();
  });

  it('rejects an unknown platform without calling the API', async () => {
    fake.platform = 'myspace';
    renderPage();

    expect(await screen.findByText('Unknown platform "myspace".')).toBeInTheDocument();
    expect(fake.posts).toEqual([]);
  });
});
