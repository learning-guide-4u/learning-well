import { z } from '@/utils/schema';
import type { SessionResponse } from '@/types/api';
import { connectionSchema } from '@/utils/connection';

/**
 * Session storage belongs to one browser tab and is cleared when the tab closes. The session is kept
 * only here, and not in the Redux store, so that it cannot appear in state or action logs. The API
 * token itself is never kept.
 */
const KEY = 'lumi.session';
const SHORTEST_RENEWAL_MS = 60_000;

const sessionSchema = z.extend(connectionSchema, {
  /** From this moment on, in milliseconds, the session should be exchanged for a newer one. */
  renewAt: z.number(),
});

/** Where the backend runs, and the session token that opens it. */
export type Session = z.output<typeof sessionSchema>;

/** A session is renewed after half its time, so that one missed renewal does no harm. */
export function toSession(address: string, answer: SessionResponse): Session {
  const wait = Math.max((answer.expires_in * 1000) / 2, SHORTEST_RENEWAL_MS);
  return { address, token: answer.access_token, renewAt: Date.now() + wait };
}

export function loadSession(): Session | null {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
    return sessionSchema.safeParse(saved).data ?? null;
  } catch {
    return null;
  }
}

export function saveSession(session: Session): void {
  sessionStorage.setItem(KEY, JSON.stringify(session));
}

export function forgetSession(): void {
  sessionStorage.removeItem(KEY);
}
