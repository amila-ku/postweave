// Component tests for Settings → Workspace.
//
// `@/lib/api` is replaced by a small in-memory fake (MSW in jsdom trips over
// ky's AbortSignal realm, see token-refresh.test.ts). The real hooks and
// React Query run, so these tests cover what the page sends and shows.
import '@testing-library/jest-dom/vitest';
import { act, cleanup, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithQuery } from '@/test-utils/render-with-query';

import WorkspaceSettingsPage from '../page';

interface FakeWorkspace {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  default_timezone: string;
  created_at: string;
  role: 'OWNER' | 'EDITOR' | 'VIEWER';
}

const fake = vi.hoisted(() => ({
  workspace: null as unknown as FakeWorkspace,
  patches: [] as Record<string, unknown>[],
  /** Replace to delay or fail a PATCH. Default: apply it and return the result. */
  onPatch: null as null | ((body: Record<string, unknown>) => Promise<unknown>),
}));

vi.mock('@/lib/api', () => {
  const reply = (value: () => Promise<unknown>) => ({ json: value });
  return {
    api: {
      get: (path: string) =>
        reply(async () => {
          if (path === 'workspaces/current') return { ...fake.workspace };
          if (path === 'auth/me')
            return { id: 'u1', email: 'owner@example.com', full_name: 'Pat Example' };
          throw new Error(`unexpected GET ${path}`);
        }),
      patch: (path: string, options: { json: Record<string, unknown> }) =>
        reply(async () => {
          if (path !== 'workspaces/current') throw new Error(`unexpected PATCH ${path}`);
          fake.patches.push(options.json);
          if (fake.onPatch) return fake.onPatch(options.json);
          fake.workspace = { ...fake.workspace, ...options.json };
          return { ...fake.workspace };
        }),
    },
  };
});

const nameInput = () => screen.getByLabelText('Workspace name') as HTMLInputElement;
const tzSelect = () => screen.getByLabelText('Default timezone') as HTMLSelectElement;
const saveButton = () => screen.getByRole('button', { name: /save changes|saving/i });

async function renderPage() {
  const view = renderWithQuery(<WorkspaceSettingsPage />);
  await waitFor(() => expect(nameInput()).toHaveValue(fake.workspace.name));
  return view;
}

beforeEach(() => {
  fake.workspace = {
    id: 'w1',
    name: 'My Workspace',
    slug: 'my-workspace',
    owner_id: 'u1',
    default_timezone: 'UTC',
    created_at: '2026-12-01T00:00:00Z',
    role: 'OWNER',
  };
  fake.patches = [];
  fake.onPatch = null;
});

afterEach(() => cleanup());

describe('Settings → Workspace', () => {
  it('shows the saved values and role, with Save off until something changes', async () => {
    fake.workspace.default_timezone = 'Asia/Colombo';
    await renderPage();

    expect(tzSelect()).toHaveValue('Asia/Colombo');
    expect(screen.getByRole('cell', { name: 'Owner' })).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });

  it('sends only the name when only the name changed', async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Acme Social');
    await user.click(saveButton());

    await screen.findByText('Saved.');
    expect(fake.patches).toEqual([{ name: 'Acme Social' }]);
    expect(saveButton()).toBeDisabled();
  });

  it('sends only the timezone when only the timezone changed', async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.selectOptions(tzSelect(), 'Europe/London');
    await user.click(saveButton());

    await screen.findByText('Saved.');
    expect(fake.patches).toEqual([{ default_timezone: 'Europe/London' }]);
  });

  it('keeps an unsaved edit when the data reloads, and takes the new value for untouched fields', async () => {
    const user = userEvent.setup();
    const { queryClient } = await renderPage();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Unsaved Edit');
    // Another session changes the timezone; then a background refetch.
    fake.workspace = { ...fake.workspace, default_timezone: 'Asia/Tokyo' };
    await act(() => queryClient.refetchQueries({ queryKey: ['workspace', 'current'] }));

    await waitFor(() => expect(tzSelect()).toHaveValue('Asia/Tokyo'));
    expect(nameInput()).toHaveValue('Unsaved Edit');

    await user.click(saveButton());
    await screen.findByText('Saved.');
    // Only the edited field is sent, so the other session's timezone survives.
    expect(fake.patches).toEqual([{ name: 'Unsaved Edit' }]);
    expect(fake.workspace.default_timezone).toBe('Asia/Tokyo');
  });

  it('locks the fields while saving and unlocks them afterwards', async () => {
    const user = userEvent.setup();
    let finish!: () => void;
    fake.onPatch = (body) =>
      new Promise((resolve) => {
        finish = () => {
          fake.workspace = { ...fake.workspace, ...body };
          resolve({ ...fake.workspace });
        };
      });
    await renderPage();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Slow Save');
    await user.click(saveButton());

    await waitFor(() => expect(saveButton()).toHaveTextContent('Saving…'));
    expect(nameInput()).toBeDisabled();
    expect(tzSelect()).toBeDisabled();

    await act(async () => finish());
    await screen.findByText('Saved.');
    expect(nameInput()).toBeEnabled();
    expect(nameInput()).toHaveValue('Slow Save');
  });

  it('sends nothing when the only change is whitespace', async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.type(nameInput(), '   ');
    await user.click(saveButton());

    await waitFor(() => expect(nameInput()).toHaveValue('My Workspace'));
    expect(fake.patches).toEqual([]);
    expect(saveButton()).toBeDisabled();
  });

  it('shows a validation message for an empty name and sends nothing', async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.clear(nameInput());
    await user.click(saveButton());

    expect(await screen.findByText('Workspace name is required.')).toBeInTheDocument();
    expect(fake.patches).toEqual([]);
  });

  it("shows the server's reason when a save is refused", async () => {
    const user = userEvent.setup();
    fake.onPatch = async () => {
      throw new Error('Only the workspace owner can change its settings');
    };
    await renderPage();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Nope');
    await user.click(saveButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Only the workspace owner can change its settings',
    );
    expect(nameInput()).toHaveValue('Nope');
  });

  it.each(['EDITOR', 'VIEWER'] as const)('is read-only for a %s', async (role) => {
    fake.workspace.role = role;
    await renderPage();

    expect(nameInput()).toBeDisabled();
    expect(tzSelect()).toBeDisabled();
    expect(saveButton()).toBeDisabled();
    expect(
      screen.getByText('Only the workspace owner can change these settings.'),
    ).toBeInTheDocument();
  });
});
