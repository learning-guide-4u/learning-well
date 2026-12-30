import { screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { expect, test } from 'vitest';
import type { SettingsChanges } from '@/types/api';
import { changed, errorAnswer, HEALTH_URL, server, SETTINGS_URL } from './server';
import { renderSignedIn } from './signedIn';

const rowOf = (label: string) => screen.getByLabelText(label).closest('tr') as HTMLElement;

async function openSettings() {
  const view = renderSignedIn('/settings');
  await screen.findByLabelText('API port');
  return view;
}

/** Accepts changes as the real backend does, and returns what was sent. */
function acceptChanges() {
  const sent: SettingsChanges[] = [];
  server.use(
    http.patch<never, { changes: SettingsChanges }>(SETTINGS_URL, async ({ request }) => {
      const { changes } = await request.json();
      sent.push(changes);
      const answer = { settings: changed(changes) };
      server.use(http.get(SETTINGS_URL, () => HttpResponse.json(answer)));
      return HttpResponse.json(answer);
    }),
  );
  return sent;
}

test('shows each value, its source and when it applies', async () => {
  await openSettings();

  expect(screen.getByLabelText('Request time-out (seconds)')).toHaveValue('30');
  expect(rowOf('Request time-out (seconds)')).toHaveTextContent('Applies now');
  expect(rowOf('API port')).toHaveTextContent('Needs restart');
  expect(screen.getByLabelText('Log level')).toBeDisabled();
  expect(rowOf('Log level')).toHaveTextContent('Fixed by the environment. Change it there.');
  expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  expect(await screen.findByText('Token accepted')).toBeInTheDocument();
});

test('sends only what changed, with the right kind of value', async () => {
  const sent = acceptChanges();
  const { user } = await openSettings();

  const port = screen.getByLabelText('API port');
  await user.clear(port);
  await user.type(port, '8100');
  const pages = screen.getByLabelText('Allowed page addresses');
  await user.type(pages, ', http://localhost:5173');
  await user.click(screen.getByRole('button', { name: 'Save changes' }));

  expect(await screen.findByText('Saved.')).toBeInTheDocument();
  expect(sent).toEqual([
    { api_port: 8100, allowed_origins: ['http://127.0.0.1:5173', 'http://localhost:5173'] },
  ]);
  await waitFor(() => expect(rowOf('API port')).toHaveTextContent('Restart to apply'));
  expect(port).toHaveValue('8100');
});

test('explains a wrong value beside the field and sends nothing', async () => {
  const sent = acceptChanges();
  const { user } = await openSettings();
  const port = screen.getByLabelText('API port');

  for (const wrong of ['abc', '80', '8000.5', '1e4', '-8000']) {
    await user.clear(port);
    await user.type(port, wrong);
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(rowOf('API port')).toHaveTextContent('Enter a whole number between 1024 and 65535');
    expect(port).toBeInvalid();
  }
  expect(sent).toEqual([]);

  await user.click(screen.getByRole('button', { name: 'Discard' }));
  expect(port).toHaveValue('8000');
  expect(port).toBeValid();
});

test('shows a refusal from the backend beside its field and keeps the typed text', async () => {
  server.use(
    http.patch(SETTINGS_URL, () =>
      HttpResponse.json(
        {
          error: {
            code: 'invalid_input',
            message: 'Nothing was saved.',
            fields: [{ field: 'allowed_origins', message: 'Use addresses on this computer.' }],
            run_id: null,
          },
        },
        { status: 422 },
      ),
    ),
  );
  const { user } = await openSettings();
  const pages = screen.getByLabelText('Allowed page addresses');
  await user.type(pages, 'x');
  await user.click(screen.getByRole('button', { name: 'Save changes' }));

  await screen.findByText('Use addresses on this computer.');
  expect(within(rowOf('Allowed page addresses')).getByText(/Use addresses/)).toBeInTheDocument();
  expect(pages).toHaveValue('http://127.0.0.1:5173x');
  expect(screen.queryByText('Saved.')).not.toBeInTheDocument();
});

test('keeps the typed text when the backend is gone', async () => {
  const { user } = await openSettings();
  server.use(
    http.get(HEALTH_URL, () => HttpResponse.error()),
    http.patch(SETTINGS_URL, () => HttpResponse.error()),
  );
  const seconds = screen.getByLabelText('Request time-out (seconds)');
  await user.type(seconds, '0');
  await user.click(screen.getByRole('button', { name: 'Save changes' }));

  expect(await screen.findByText(/Nothing answered at/)).toBeInTheDocument();
  expect(seconds).toHaveValue('300');

  await user.click(screen.getByRole('button', { name: 'Test connection' }));
  await user.click(await screen.findByRole('button', { name: 'Test connection' }));
  expect(await screen.findByText(/Your changes are kept here/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();
});

test('offers to try again when the settings cannot be loaded', async () => {
  server.use(http.get(SETTINGS_URL, () => errorAnswer(500, 'internal', 'See the log.')));
  const { user } = renderSignedIn('/settings');

  await screen.findByText(/Could not load settings/);
  server.resetHandlers();
  await user.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByLabelText('API port')).toBeInTheDocument();
});

test('changes and remembers the appearance', async () => {
  const { user } = await openSettings();

  await user.click(screen.getByRole('radio', { name: 'dark' }));
  expect(document.documentElement).toHaveClass('theme-dark');
  expect(localStorage.getItem('lumi.theme')).toBe('dark');

  await user.click(screen.getByRole('radio', { name: 'high contrast' }));
  expect(document.documentElement).toHaveClass('theme-dark', 'theme-contrast');

  await user.click(screen.getByRole('radio', { name: 'light' }));
  expect(document.documentElement).not.toHaveClass('theme-dark');
  expect(document.documentElement).not.toHaveClass('theme-contrast');
});

test('has no accessibility problems', async () => {
  const { container } = await openSettings();

  const { violations } = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false } },
  });

  expect(violations.map(({ id }) => id)).toEqual([]);
});
