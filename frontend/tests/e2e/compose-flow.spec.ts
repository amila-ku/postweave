/**
 * Compose flow E2E (CLAUDE.md §16.8).
 *
 * Foundation scope: this verifies the chat shell renders and that an injected
 * SSE stream drives the store. Backend reachability is NOT required — we
 * fulfil `/api/v1/compose/stream` with a canned stream so the page wiring
 * can be exercised in isolation.
 */
import { expect, test } from '@playwright/test';

const SSE = (events: object[]): string =>
  events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');

test.describe('compose flow', () => {
  test('shows empty state and suggestion chips', async ({ page }) => {
    await page.goto('/compose');

    await expect(page.getByRole('heading', { name: 'Compose' })).toBeVisible();
    await expect(
      page.getByText('What would you like to post today?'),
    ).toBeVisible();

    const chips = page.getByTestId('suggestion-chip');
    await expect(chips).toHaveCount(3);
  });

  test('sends a message and renders streamed assistant reply', async ({ page }) => {
    // Mock the SSE endpoint so the test doesn't need a live backend.
    await page.route('**/api/v1/compose/stream', async (route) => {
      const body = SSE([
        { type: 'RUN_STARTED', run_id: 'run-1' },
        { type: 'TEXT_MESSAGE_CONTENT', delta: "Got it — let's start.", message_id: 'asst-1' },
        {
          type: 'TOOL_CALL_START',
          payload: {
            a2ui_version: '0.8',
            components: [
              {
                id: 'platform-picker-01',
                type: 'PlatformPicker',
                props: { available: ['instagram', 'twitter'], selected: [] },
              },
            ],
          },
        },
        { type: 'RUN_FINISHED', run_id: 'run-1' },
      ]);
      await route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body,
      });
    });

    await page.goto('/compose');

    const input = page.getByTestId('chat-input');
    await input.fill('Post something fun on Instagram and Twitter.');
    await page.getByTestId('chat-send').click();

    // User bubble appears.
    await expect(
      page.getByTestId('chat-message-user').last(),
    ).toContainText('Post something fun');

    // Assistant text streams in.
    await expect(
      page.getByTestId('chat-message-assistant').last(),
    ).toContainText("Got it", { timeout: 5_000 });

    // AG-UI card mounts.
    await expect(page.locator('[data-agui-type="PlatformPicker"]')).toBeVisible({ timeout: 5_000 });
  });

  test('falls back to error bubble after backoff exhaustion', async ({ page }) => {
    let calls = 0;
    await page.route('**/api/v1/compose/stream', async (route) => {
      calls += 1;
      await route.abort('failed');
    });

    await page.goto('/compose');
    await page.getByTestId('chat-input').fill('Test reconnect');
    await page.getByTestId('chat-send').click();

    // Should retry 3 times (4 total attempts) then surface an error.
    await expect(page.getByRole('alert')).toBeVisible({ timeout: 10_000 });
    expect(calls).toBeGreaterThanOrEqual(3);

    // Input is re-enabled after error.
    await expect(page.getByTestId('chat-input')).toBeEnabled();
  });
});
