import type { Repeat } from '@/types/api';
import type { Job, JobStatus, Reminder } from '@/types/work';
import type { Tone } from '@/components/atoms/Pill/Pill';
import { addDays, formatDue, wallClock } from './dates';
import { showRepeat, weekdayOf } from './calendar';

/** A moment as people say it, such as "Today, 17:00". */
export const whenOf = (time: string, now?: number): string =>
  formatDue({ at: time, zone: 'UTC' }, now);

export const STATUS: Record<JobStatus, [Tone, string]> = {
  running: ['success', 'Running'],
  waiting: ['neutral', 'Waiting'],
  retrying: ['warning', 'Failed, tries again'],
  failed: ['error', 'Gave up'],
  done: ['success', 'Finished'],
  cancelled: ['neutral', 'Cancelled'],
  dropped: ['neutral', 'Dropped'],
};

const KINDS = {
  import: 'Import',
  reminder: 'Reminder',
  briefing: 'Briefing',
  index: 'Documents',
  run: 'Assistant',
  workflow: 'Workflow',
  test: 'Quality test',
} as const;
export const kindOf = (job: Job): string => KINDS[job.kind];

/** A length of time in words, such as "40 s" or "about 3 min". */
export function showLength(milliseconds: number): string {
  const seconds = Math.max(1, Math.round(milliseconds / 1000));
  if (seconds < 90) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  return minutes < 90 ? `about ${minutes} min` : `about ${Math.round(minutes / 60)} h`;
}

export const percentOf = (done: number, total: number): number =>
  total ? Math.floor((100 * done) / total) : 0;

/** How long a job will still take, if it goes on as before. Null while it is too early to say. */
export function timeLeft(job: Job, now: number): string | null {
  if (job.status !== 'running' || !job.started_at || !job.total || !job.done) return null;
  const passed = now - Date.parse(job.started_at);
  if (passed < 2_000 || job.done >= job.total) return null;
  return `${showLength((passed / job.done) * (job.total - job.done))} left`;
}

/** Tells in a sentence why a job waits, failed, was late or was dropped. */
export function explainJob(job: Job, now: number): string {
  const parts: string[] = [];
  const due = whenOf(job.due_at, now);
  if (job.missed === 'late') parts.push(`Late, because Lumi was off. It was due ${due}.`);
  if (job.missed === 'merged') parts.push(`${job.times} missed times became this one.`);
  if (job.missed === 'dropped') {
    const what = job.times > 1 ? `${job.times} times passed, the last one ${due}` : `Due ${due}`;
    const why = job.kind === 'briefing' ? 'An old briefing is of no use.' : 'Dropped by your rule.';
    parts.push(`${what}, while Lumi was off. ${why}`);
  }
  if (job.status === 'waiting') {
    if (job.waits_for === 'pause') parts.push('You paused this kind of job.');
    if (job.waits_for === 'place') parts.push('All places are in use. It starts when one is free.');
  }
  if (job.status === 'retrying') {
    const wait = Date.parse(job.next_try_at) - now;
    parts.push(`${job.note} ${wait > 0 ? `Next try in ${showLength(wait)}.` : 'It starts again.'}`);
  } else if (job.status === 'failed') {
    const tries = job.tries === 1 ? 'one try' : `${job.tries} tries`;
    parts.push(`${job.note} Gave up after ${tries}.`);
  } else if (job.kind !== 'briefing' && job.note) parts.push(job.note);
  return parts.join(' ');
}

export const RULES = {
  late: 'Run late if missed',
  merge: 'Merge if several were missed',
  drop: 'Drop if missed',
} as const;

/** The repeats that the form offers. A reminder from elsewhere can have another one. */
export const REPEATS = {
  '': 'Does not repeat',
  day: 'Every day',
  weekdays: 'Every weekday, Monday to Friday',
  week: 'Every week',
  month: 'Every month',
  year: 'Every year',
} as const;
export type RepeatName = keyof typeof REPEATS;

const WORKDAYS: Repeat['weekdays'] = ['mon', 'tue', 'wed', 'thu', 'fri'];
const plain = { interval: 1, weekdays: [], week_of_month: null, until: null, count: null };

export function toRepeat(name: RepeatName): Repeat | null {
  if (name === '') return null;
  if (name === 'weekdays') return { ...plain, every: 'week', weekdays: WORKDAYS };
  return { ...plain, every: name };
}

/** Returns the name of a repeat, or null if the form does not offer it. */
export function repeatName(repeat: Repeat | null): RepeatName | null {
  const names = Object.keys(REPEATS) as RepeatName[];
  const isSame = (name: RepeatName) => {
    const other = toRepeat(name);
    if (!repeat || !other) return repeat === other;
    return (Object.keys(other) as (keyof Repeat)[]).every(
      (key) => JSON.stringify(repeat[key]) === JSON.stringify(other[key]),
    );
  };
  return names.find(isSame) ?? null;
}

/** A reminder for weekdays cannot start on a Saturday, so it starts on the Monday after. */
export function firstDay(day: string, name: RepeatName): string {
  const weekday = weekdayOf(day);
  if (name !== 'weekdays' || (weekday !== 0 && weekday !== 6)) return day;
  return addDays(day, weekday === 6 ? 2 : 1);
}

export function showRule({ start, repeat }: Reminder): string {
  if (!repeat) return 'once';
  const text = showRepeat({ start }, repeat);
  return text.charAt(0).toLowerCase() + text.slice(1);
}

/** The clock time of a reminder in its own zone, such as "07:30". */
export const clockOf = ({ at, zone }: Reminder['start']): string =>
  wallClock(Date.parse(at), zone).slice(11, 16);
