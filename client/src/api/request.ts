import type { ErrorResponse } from '@/types/api';
import type { Failure, FailureKind } from '@/types/failure';
import { shortAddress } from '@/utils/connection';

/** Longer than any quick call needs. Calls that do slow work pass their own limit. */
const DEFAULT_TIMEOUT_MS = 15_000;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  /** Lets the caller cancel the call. */
  signal?: AbortSignal;
  timeoutMs?: number;
}

/** Where to send a call. Only signing in has no token yet. */
export interface Target {
  address: string;
  token?: string;
}

export type Result<T> = { data: T } | { failure: Failure };

/**
 * The only function that talks to the backend. It adds the token, stops slow calls, and turns every
 * error into a friendly message.
 */
export async function request<T>(
  target: Target,
  path: `/${string}`,
  { method = 'GET', body, signal, timeoutMs = DEFAULT_TIMEOUT_MS }: RequestOptions = {},
): Promise<Result<T>> {
  const address = shortAddress(target.address);
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const cancel = () => controller.abort();
  signal?.addEventListener('abort', cancel);
  if (signal?.aborted) cancel();

  try {
    const response = await fetch(target.address + path, {
      method,
      headers: {
        ...(target.token === undefined ? {} : { Authorization: `Bearer ${target.token}` }),
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error', // A redirect could send the token to another address.
    });
    if (response.status === 204) return { data: undefined as T }; // Done, with nothing to tell.
    const answer = parseJson(await response.text());
    if (response.ok && answer !== undefined) return { data: answer as T };
    return { failure: explainAnswer(response.status, answer, address) };
  } catch {
    if (signal?.aborted) return { failure: failure('cancelled', 'Cancelled.', '') };
    if (timedOut) {
      return {
        failure: failure(
          'timed_out',
          `${address} is not answering in time.`,
          `Something is running there, but it did not reply within ${Math.round(timeoutMs / 1000)} seconds. Wait a moment and try again, or restart the backend.`,
        ),
      };
    }
    return {
      failure: failure(
        'unreachable',
        `Nothing answered at ${address}.`,
        'Is the backend running, and is the port right?',
      ),
    };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', cancel);
  }
}

function explainAnswer(status: number, answer: unknown, address: string): Failure {
  if (!isErrorResponse(answer)) {
    return failure(
      'not_lumi',
      `${address} answered, but it is not Lumi.`,
      'Another program may be using this port. Check the port in the backend settings.',
    );
  }
  const { code, message, fields, run_id: runId, conflict } = answer.error;
  if (code === 'session_expired') {
    return failure('session_expired', 'Your session has ended.', message, { runId });
  }
  if (code === 'link_rejected') {
    return failure(
      'link_rejected',
      'This sign-in link no longer works.',
      'A link works once and only for a minute. Run the open command again, or enter your access token.',
      { runId },
    );
  }
  if (status === 401) {
    return failure(
      'token_rejected',
      'The token was rejected.',
      'Check for a space at the end, or copy it again from your backend settings.',
      { runId },
    );
  }
  if (code === 'changed_elsewhere') {
    const title = 'This changed somewhere else.';
    // A file has no conflict to show, but the message says what happened to it.
    if (!conflict) return failure('changed_elsewhere', title, message, { runId });
    return failure('changed_elsewhere', title, 'Nothing was saved.', { runId, conflict });
  }
  if (code === 'outside_folders') {
    return failure('outside', 'This is outside the folders you allowed.', message, { runId });
  }
  if (code === 'timed_out') {
    return failure('timed_out', 'The backend took too long.', message, { runId });
  }
  if (code === 'too_many_requests') {
    return failure('too_many', 'Lumi is very busy.', message, { runId });
  }
  if (status >= 500) return failure('server', 'The backend had a problem.', message, { runId });
  return failure('refused', 'The backend refused this.', message, { fields, runId });
}

function failure(
  kind: FailureKind,
  title: string,
  message: string,
  extra: Partial<Pick<Failure, 'fields' | 'runId' | 'conflict'>> = {},
): Failure {
  return { kind, title, message, fields: [], runId: null, ...extra };
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function isErrorResponse(answer: unknown): answer is ErrorResponse {
  const error = (answer as Partial<ErrorResponse> | null | undefined)?.error;
  return typeof error?.code === 'string' && typeof error.message === 'string';
}
