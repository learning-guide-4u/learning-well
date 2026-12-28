import { delay, http, HttpResponse } from 'msw';
import { expect, test, vi } from 'vitest';
import { request } from '@/api/request';
import { BACKEND, errorAnswer, server, status, STATUS_URL, SESSION_TOKEN } from './server';

const connection = { address: BACKEND, token: SESSION_TOKEN };

async function failureOf(options = {}) {
  const result = await request(connection, '/api/v1/status', options);
  if (!('failure' in result)) throw new Error('The call should have failed');
  return result.failure;
}

test('returns the data and keeps the token out of the address', async () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch');

  expect(await request(connection, '/api/v1/status')).toEqual({ data: status });

  expect(String(fetchSpy.mock.calls[0]?.[0])).toBe(STATUS_URL);
  fetchSpy.mockRestore();
});

test('tells the usual problems apart', async () => {
  server.use(http.get(STATUS_URL, () => HttpResponse.error()));
  expect(await failureOf()).toMatchObject({ kind: 'unreachable' });

  server.use(http.get(STATUS_URL, () => errorAnswer(401, 'token_rejected', 'No.')));
  expect(await failureOf()).toMatchObject({ kind: 'token_rejected', runId: 'run-1' });

  server.use(http.get(STATUS_URL, () => errorAnswer(401, 'session_expired', 'Sign in again.')));
  expect(await failureOf()).toMatchObject({ kind: 'session_expired', message: 'Sign in again.' });

  server.use(http.get(STATUS_URL, () => errorAnswer(504, 'timed_out', 'Too slow.')));
  expect(await failureOf()).toMatchObject({ kind: 'timed_out', message: 'Too slow.' });

  server.use(http.get(STATUS_URL, () => errorAnswer(429, 'too_many_requests', 'Wait.')));
  expect(await failureOf()).toMatchObject({ kind: 'too_many', message: 'Wait.' });

  server.use(http.get(STATUS_URL, () => errorAnswer(500, 'internal', 'Look in the log.')));
  expect(await failureOf()).toMatchObject({ kind: 'server', message: 'Look in the log.' });
});

test.each([
  ['a web page', () => HttpResponse.html('<!doctype html>')],
  ['another error', () => new HttpResponse('Not found', { status: 404 })],
  ['other JSON', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })],
])('recognises another program by %s', async (_, answer) => {
  server.use(http.get(STATUS_URL, answer));

  expect(await failureOf()).toMatchObject({ kind: 'not_lumi' });
});

test('stops a slow call', async () => {
  server.use(http.get(STATUS_URL, () => delay('infinite')));

  expect(await failureOf({ timeoutMs: 30 })).toMatchObject({ kind: 'timed_out' });
});

test('can be cancelled before and during the call', async () => {
  server.use(http.get(STATUS_URL, () => delay('infinite')));
  const controller = new AbortController();
  const call = failureOf({ signal: controller.signal });
  controller.abort();

  expect(await call).toMatchObject({ kind: 'cancelled' });
  expect(await failureOf({ signal: controller.signal })).toMatchObject({ kind: 'cancelled' });
});
