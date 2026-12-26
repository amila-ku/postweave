// Component tests for the Post for Me connect return page.
//
// Rendered under <StrictMode> on purpose: React's dev double mount is what
// left the page stuck on "Finishing your connection" after a successful sync.
import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import ConnectReturnPage from '../page';

const nav = vi.hoisted(() => ({
  push: vi.fn(),
  platform: 'postforme',
}));
const syncMock = vi.hoisted(() => ({
  mutateAsync: vi.fn(),
}));

vi.mock('next/navigation', () => ({
  useParams: () => ({ platform: nav.platform }),
  useRouter: () => ({ push: nav.push }),
}));

vi.mock('@/hooks/use-channels', () => ({
  useSyncChannel: () => syncMock,
}));

vi.mock('@/lib/api', () => ({
  ApiError: class ApiError extends Error {
    problem = { title: 'error', detail: '' };
  },
}));

function visit(query: string) {
  window.history.pushState({}, '', `/channels/${nav.platform}/return?${query}`);
  render(
    <StrictMode>
      <ConnectReturnPage />
    </StrictMode>,
  );
}

describe('ConnectReturnPage', () => {
  beforeEach(() => {
    nav.push.mockReset();
    nav.platform = 'postforme';
    // Resolve on a later tick, after StrictMode's unmount/remount.
    syncMock.mutateAsync.mockReset().mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve({ synced: 1 }), 0)),
    );
  });

  afterEach(() => {
    cleanup();
  });

  it('syncs once and goes to Channels after a successful connect', async () => {
    visit('provider=instagram&isSuccess=true&accountIds=spc_1');

    await waitFor(() => expect(nav.push).toHaveBeenCalledWith('/channels'));
    expect(syncMock.mutateAsync).toHaveBeenCalledTimes(1);
    expect(syncMock.mutateAsync).toHaveBeenCalledWith('instagram');
  });

  it('removes the provider ids from the address bar', async () => {
    visit('provider=instagram&isSuccess=true&accountIds=spc_1');

    expect(window.location.search).toBe('');
    await waitFor(() => expect(nav.push).toHaveBeenCalled());
  });

  it('shows an error when no account came back', async () => {
    syncMock.mutateAsync.mockResolvedValue({ synced: 0 });
    visit('provider=instagram&isSuccess=true');

    expect(await screen.findByText(/No Instagram account came back/)).toBeInTheDocument();
    expect(nav.push).not.toHaveBeenCalled();
  });

  it("shows Post for Me's error and does not sync when the connect failed", async () => {
    visit('provider=instagram&isSuccess=false&error=Access%20denied');

    expect(await screen.findByText('Access denied')).toBeInTheDocument();
    expect(syncMock.mutateAsync).not.toHaveBeenCalled();
  });

  it('reads the platform from the route on per-platform return URLs', async () => {
    nav.platform = 'facebook';
    visit('isSuccess=true');

    await waitFor(() => expect(syncMock.mutateAsync).toHaveBeenCalledWith('facebook'));
  });
});
