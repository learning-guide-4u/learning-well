import type { Due } from '@/types/api';
import { formatTime } from './formatTime';

const DAY_MS = 86_400_000;

/** The time zone of this computer, such as Asia/Kolkata. */
export const localZone = (): string => new Intl.DateTimeFormat().resolvedOptions().timeZone;

/** What a clock in the zone shows, as "2026-03-03 17:00:00". */
export function wallClock(milliseconds: number, zone = localZone()): string {
  // Swedish writes dates in exactly this form.
  const style = { dateStyle: 'short', timeStyle: 'medium', timeZone: zone } as const;
  return new Intl.DateTimeFormat('sv-SE', style).format(milliseconds);
}

export const today = (now = Date.now()): string => wallClock(now).slice(0, 10);

/**
 * Turns a clock time in a zone into an exact moment. Returns null for a time that the clocks skip,
 * such as 02:30 on the night when summer time starts.
 */
export function toInstant(date: string, time: string, zone: string): string | null {
  const wanted = Date.parse(`${date}T${time}:00Z`);
  const offset = (at: number) => Date.parse(`${wallClock(at, zone).replace(' ', 'T')}Z`) - at;
  // The offset depends on the moment, which is not known yet. The second step corrects the first.
  const guess = wanted - offset(wanted);
  const at = wanted - offset(guess);
  return wallClock(at, zone) === `${date} ${time}:00` ? new Date(at).toISOString() : null;
}

/** A due date as people say it: "Today, 17:00", "Tomorrow" or "Fri 6 Mar". */
export function formatDue(due: Due, now = Date.now()): string {
  if (typeof due === 'string') return formatDay(due, now);
  const at = Date.parse(due.at);
  return `${formatDay(wallClock(at).slice(0, 10), now)}, ${formatTime(at)}`;
}

export function isPast(due: Due, now = Date.now()): boolean {
  return typeof due === 'string' ? due < today(now) : Date.parse(due.at) < now;
}

function formatDay(day: string, now: number): string {
  const current = today(now);
  const distance = (Date.parse(day) - Date.parse(current)) / DAY_MS;
  if (distance === 0) return 'Today';
  if (distance === 1) return 'Tomorrow';
  if (distance === -1) return 'Yesterday';
  return new Intl.DateTimeFormat(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: day.slice(0, 4) === current.slice(0, 4) ? undefined : 'numeric',
    timeZone: 'UTC',
  }).format(Date.parse(day));
}
