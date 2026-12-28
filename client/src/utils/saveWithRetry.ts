import type { Failure, FailureKind } from '@/types/failure';

const WAITS_MS = [800, 2_500];
/** Problems that often go away by themselves. */
const WORTH_RETRYING: FailureKind[] = ['unreachable', 'timed_out', 'server', 'too_many'];

export const TRIES = WAITS_MS.length + 1;

export type SaveResult<T> = { data: T } | { failure: Failure };

/**
 * Sends a save up to three times. `send` must use the same save id each time. The backend then
 * carries it out only once, even if an earlier answer was lost on the way.
 */
export async function saveWithRetry<T>(
  send: () => PromiseLike<{ data?: T; error?: unknown }>,
  onRetry?: (attempt: number) => void,
): Promise<SaveResult<T>> {
  for (let attempt = 1; ; attempt += 1) {
    const { data, error } = await send();
    if (!error) return { data: data as T };
    const failure = toFailure(error);
    const wait = WAITS_MS[attempt - 1];
    if (wait === undefined || !WORTH_RETRYING.includes(failure.kind)) return { failure };
    onRetry?.(attempt + 1);
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
}

/** The API layer always gives a Failure. Anything else is a mistake in the app itself. */
export function toFailure(error: unknown): Failure {
  if (error && typeof error === 'object' && 'kind' in error) return error as Failure;
  const message = 'Reload the page and try again.';
  return { kind: 'server', title: 'Something went wrong.', message, fields: [], runId: null };
}
