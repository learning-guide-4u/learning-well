import { screen, waitFor } from '@testing-library/react';
import type { UserEvent } from '@testing-library/user-event';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { expect, test } from 'vitest';
import { renderApp } from './renderApp';
import {
  errorAnswer,
  LINK_CODE,
  LINK_URL,
  server,
  SESSION_TOKEN,
  SESSION_URL,
  sessionAnswer,
  TOKEN,
} from './server';

const addressBox = () => screen.getByLabelText(/Backend address/);
const tokenBox = () => screen.getByLabelText(/Access token/);

async function connectWith(user: UserEvent, token: string) {
  await user.clear(tokenBox());
  await user.type(tokenBox(), token);
  await user.click(screen.getByRole('button', { name: 'Connect' }));
}

test('signs in, stays signed in for this tab, and signs out on request', async () => {
  const { user, store, unmount } = renderApp('/settings');
  await connectWith(user, TOKEN);

  expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument();
  // The API token is not kept anywhere, and the session only in this tab.
  expect(JSON.stringify(sessionStorage)).not.toContain(TOKEN);
  expect(JSON.stringify(sessionStorage)).toContain(SESSION_TOKEN);
  expect(JSON.stringify(store.getState())).not.toContain(TOKEN);
  expect(JSON.stringify(store.getState())).not.toContain(SESSION_TOKEN);
  expect(localStorage).toHaveLength(0);

  unmount();
  renderApp('/settings');
  await user.click(await screen.findByRole('button', { name: 'Forget this token' }));
  expect(tokenBox()).toHaveValue('');
  expect(sessionStorage).toHaveLength(0);
});

test('a sign-in link opens Lumi without typing, and its code leaves the address bar', async () => {
  let calls = 0;
  server.use(
    http.post(LINK_URL, () => {
      calls += 1;
      return undefined; // Passes the request on to the usual answer.
    }),
  );
  const { store } = renderApp(`/connect#backend=127.0.0.1%3A8000&code=${LINK_CODE}`, true);

  expect(screen.getByRole('status')).toHaveTextContent('Signing in…');
  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
  expect(calls).toBe(1);
  expect(JSON.stringify(sessionStorage)).not.toContain(LINK_CODE);
  expect(JSON.stringify(store.getState())).not.toContain(LINK_CODE);
});

test('an old link says what to do, and the token still works', async () => {
  const { user } = renderApp('/connect#backend=127.0.0.1%3A8000&code=used');

  expect(await screen.findByRole('alert')).toHaveTextContent('This sign-in link no longer works.');
  expect(addressBox()).toHaveValue('127.0.0.1:8000');
  await connectWith(user, TOKEN);
  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
});

test('points out a space at the end before sending anything', async () => {
  const { user } = renderApp();
  await connectWith(user, `${TOKEN} `);

  expect(await screen.findByText('There is a space at the end. Remove it.')).toBeInTheDocument();
  expect(tokenBox()).toBeInvalid();
  expect(tokenBox()).toHaveValue(`${TOKEN} `);
});

test('wrong token, stopped backend and slow reply look different and say what to do', async () => {
  const { user } = renderApp();

  await connectWith(user, 'wrong');
  expect(await screen.findByRole('alert')).toHaveTextContent('The token was rejected.');
  await waitFor(() => expect(tokenBox()).toHaveFocus());
  expect(screen.getByText('Token rejected by the backend')).toBeInTheDocument();
  expect(screen.queryByText('Try this:')).not.toBeInTheDocument();

  server.use(http.post(SESSION_URL, () => HttpResponse.error()));
  await connectWith(user, TOKEN);
  await screen.findByText('Nothing answered at 127.0.0.1:8000.');
  expect(addressBox()).toHaveFocus();
  expect(screen.getByText('Start the backend from its folder.')).toBeInTheDocument();

  server.use(http.post(SESSION_URL, () => errorAnswer(504, 'timed_out', 'Lumi stopped waiting.')));
  await connectWith(user, TOKEN);
  expect(await screen.findByText('The backend took too long.')).toBeInTheDocument();

  await connectWith(user, `${TOKEN} `);
  expect(await screen.findByText(/space at the end. Remove/)).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('locks the form while connecting and sends only one request', async () => {
  let calls = 0;
  let answer = () => {};
  const isTime = new Promise<void>((resolve) => (answer = resolve));
  server.use(
    http.post(SESSION_URL, async () => {
      calls += 1;
      await isTime;
      return sessionAnswer();
    }),
  );
  const { user } = renderApp('/connect');
  await user.type(tokenBox(), TOKEN);
  await user.dblClick(screen.getByRole('button', { name: 'Connect' }));

  expect(screen.getByRole('button', { name: 'Connecting…' })).toHaveAttribute('aria-disabled');
  expect(tokenBox()).toHaveAttribute('readonly');
  answer();
  expect(await screen.findByRole('button', { name: /^Connected/ })).toBeInTheDocument();
  expect(calls).toBe(1);
});

test('hides the token until asked', async () => {
  const { user } = renderApp();

  expect(tokenBox()).toHaveAttribute('type', 'password');
  await user.click(screen.getByRole('button', { name: 'Show token' }));
  expect(tokenBox()).toHaveAttribute('type', 'text');
});

test('has no accessibility problems, also with an error', async () => {
  const { container, user } = renderApp();
  await connectWith(user, 'wrong');
  await screen.findByRole('alert');

  // The test browser does not draw, so it cannot measure colours.
  const { violations } = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false } },
  });

  expect(violations.map((violation) => violation.id)).toEqual([]);
});
