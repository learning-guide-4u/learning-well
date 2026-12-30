import { act, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { delay, http, HttpResponse } from 'msw';
import { expect, test } from 'vitest';
import { loadSession } from '@/api/session';
import { disconnect } from '@/store/store';
import {
  errorAnswer,
  HEALTH_URL,
  RENEW_URL,
  server,
  SESSION_TOKEN,
  sessionAnswer,
  status,
  STATUS_URL,
} from './server';
import { renderSignedIn } from './signedIn';

function stopBackend() {
  server.use(
    http.get(HEALTH_URL, () => HttpResponse.error()),
    http.get(STATUS_URL, () => HttpResponse.error()),
  );
}

test('shows the areas, the current page and the connection', async () => {
  const { user } = renderSignedIn();

  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(document.title).toBe('Home · Lumi');

  await user.click(screen.getByRole('link', { name: 'Settings' }));
  await waitFor(() => expect(document.title).toBe('Settings · Lumi'));
  expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('aria-current', 'page');
});

test('a phone has a menu with names, which closes after a choice', async () => {
  const { user } = renderSignedIn();
  const open = await screen.findByRole('button', { name: 'Menu' });
  await user.click(open);
  const menu = within(screen.getByRole('dialog', { name: 'Lumi' }));
  expect(menu.getAllByRole('link').length).toBeGreaterThan(20);
  expect(menu.getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page');
  const rules = { 'color-contrast': { enabled: false } }; // Needs a real browser.
  expect((await axe.run(document.body, { rules })).violations).toEqual([]);

  await user.keyboard('{Escape}');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(open).toHaveFocus();

  await user.click(open);
  await user.click(within(screen.getByRole('dialog')).getByRole('link', { name: 'Settings' }));
  await waitFor(() => expect(document.title).toBe('Settings · Lumi'));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('says that the backend is not reachable, and recovers', async () => {
  stopBackend();
  const { user } = renderSignedIn();

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Backend not reachable. Retrying every 5 s.',
  );
  expect(screen.getByRole('button', { name: 'Not reachable' })).toBeInTheDocument();
  expect(screen.getByText('Lumi cannot reach its backend')).toBeInTheDocument();

  server.resetHandlers();
  await user.click(screen.getByRole('button', { name: 'Retry now' }));
  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('one failed check after connecting is not yet a problem', async () => {
  const { user } = renderSignedIn();
  await user.click(await screen.findByRole('button', { name: /^Connected/ }));
  stopBackend();

  await user.click(screen.getByRole('button', { name: 'Check now' }));
  expect(await screen.findByRole('button', { name: 'Reconnecting…' })).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();

  await user.click(await screen.findByRole('button', { name: 'Check now' }));
  expect(await screen.findByRole('button', { name: 'Not reachable' })).toBeInTheDocument();
});

test('a rejected token leads back to the connect screen with the same address', async () => {
  server.use(http.get(STATUS_URL, () => errorAnswer(401, 'token_rejected', 'No.')));
  const { user } = renderSignedIn();

  expect(await screen.findByRole('alert')).toHaveTextContent('Token rejected.');
  await user.click(screen.getByRole('button', { name: 'Update token' }));
  expect(screen.getByLabelText(/Backend address/)).toHaveValue('127.0.0.1:8000');
});

test('an ended session asks the user to sign in again', async () => {
  server.use(http.get(STATUS_URL, () => errorAnswer(401, 'session_expired', 'Sign in again.')));
  const { user } = renderSignedIn();

  expect(await screen.findByRole('alert')).toHaveTextContent('Your session has ended.');
  expect(screen.getByRole('button', { name: 'Session ended' })).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(screen.getByLabelText(/Access token/)).toHaveValue('');
  expect(sessionStorage).toHaveLength(0);
});

test('renews an old session once, without the user noticing', async () => {
  let renewals = 0;
  server.use(
    http.post(RENEW_URL, ({ request }) => {
      renewals += 1;
      expect(request.headers.get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`);
      return sessionAnswer('a-newer-session');
    }),
  );
  renderSignedIn('/', Date.now() - 1);

  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
  await waitFor(() => expect(loadSession()?.token).toBe('a-newer-session'));
  expect(loadSession()?.renewAt).toBeGreaterThan(Date.now() + 11 * 3_600_000);
  expect(renewals).toBe(1);
});

test('a renewal that ends after signing out does not sign in again', async () => {
  let answered = false;
  server.use(
    http.post(RENEW_URL, async () => {
      await delay(50);
      answered = true;
      return sessionAnswer('a-newer-session');
    }),
  );
  const { store } = renderSignedIn('/', Date.now() - 1);
  act(() => store.dispatch(disconnect()));

  await waitFor(() => expect(answered).toBe(true));
  await delay(30);
  expect(sessionStorage).toHaveLength(0);
});

test('says what is wrong with a key that is there', async () => {
  const problem = 'Lumi cannot tell whose key it is.';
  server.use(
    http.get(STATUS_URL, () =>
      HttpResponse.json({ ...status, llm_key_present: false, llm_key_problem: problem }),
    ),
  );
  renderSignedIn('/');
  expect(await screen.findByRole('alert')).toHaveTextContent(problem);
});

test('explains how to add a missing LLM key', async () => {
  server.use(http.get(STATUS_URL, () => HttpResponse.json({ ...status, llm_key_present: false })));
  const { user } = renderSignedIn();

  expect(await screen.findByRole('alert')).toHaveTextContent('The LLM key is missing.');
  expect(screen.getByRole('button', { name: 'LLM key missing' })).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'How to fix' }));
  expect(screen.getByText(/without a restart/)).toBeInTheDocument();
});

test('shows only the most serious problem and lists all of them in the menu', async () => {
  server.use(
    http.get(STATUS_URL, () =>
      HttpResponse.json({
        ...status,
        llm_key_present: false,
        settings_problem: 'log_level: wrong.',
        waiting_for_restart: ['api_port'],
      }),
    ),
  );
  const { user } = renderSignedIn();

  expect(await screen.findAllByRole('alert')).toHaveLength(1);
  const pill = screen.getByRole('button', { name: 'LLM key missing' });
  await user.click(pill);
  const [menu] = within(pill.parentElement ?? document.body).getAllByRole('list');
  expect(within(menu ?? document.body).getAllByRole('listitem')).toHaveLength(3);
  expect(menu).toHaveTextContent('Waiting: API port.');

  await user.keyboard('{Escape}');
  expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
  expect(pill).toHaveFocus();
});

test('has no accessibility problems', async () => {
  stopBackend();
  const { container } = renderSignedIn();
  await screen.findByRole('alert');

  const { violations } = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false } },
  });

  expect(violations.map(({ id }) => id)).toEqual([]);
});
