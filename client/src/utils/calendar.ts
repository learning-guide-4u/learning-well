import type { CalendarEvent, CalendarItem, Due, Repeat } from '@/types/api';
import { addDays, showDay, toInstant, wallClock, zoneOffset } from './dates';
import { formatTime } from './formatTime';

export const VIEWS = ['day', 'week', 'month'] as const;
export type CalendarView = (typeof VIEWS)[number];

const FULL_DAY = 1440;
/** An event is drawn at least this long, in minutes, so that it can be read and clicked. */
const SHORTEST = 30;

/** 0 is Sunday. */
export const weekdayOf = (day: string): number => new Date(Date.parse(day)).getUTCDay();

/** The seven days of the week that contains the day. */
function weekOf(day: string, firstWeekday: number): string[] {
  const first = addDays(day, -((weekdayOf(day) - firstWeekday + 7) % 7));
  return Array.from({ length: 7 }, (_, index) => addDays(first, index));
}

/** The days on the screen. A month is shown in whole weeks, so it also has a few other days. */
export function daysOf(view: CalendarView, day: string, firstWeekday: number): string[] {
  if (view === 'day') return [day];
  if (view === 'week') return weekOf(day, firstWeekday);
  const month = day.slice(0, 7);
  const days: string[] = [];
  let week = weekOf(`${month}-01`, firstWeekday);
  while (days.length === 0 || week[0]?.startsWith(month)) {
    days.push(...week);
    week = week.map((date) => addDays(date, 7));
  }
  return days;
}

/** The same day some months later, or the last day of that month if it is shorter. */
function addMonths(day: string, months: number): string {
  const [year = 0, month = 1, date = 1] = day.split('-').map(Number);
  const last = new Date(Date.UTC(year, month + months, 0));
  return addDays(last.toISOString().slice(0, 10), Math.min(0, date - last.getUTCDate()));
}

/** One screen back or forward. */
export function turnPage(view: CalendarView, day: string, steps: 1 | -1): string {
  return view === 'month'
    ? addMonths(day, steps)
    : addDays(day, view === 'week' ? 7 * steps : steps);
}

/** Where a key leads from a day, or null for a key without a meaning. */
export function moveByKey(key: string, day: string, firstWeekday: number): string | null {
  const week = weekOf(day, firstWeekday);
  const targets: Record<string, string | undefined> = {
    ArrowLeft: addDays(day, -1),
    ArrowRight: addDays(day, 1),
    ArrowUp: addDays(day, -7),
    ArrowDown: addDays(day, 7),
    Home: week[0],
    End: week[6],
    PageUp: addMonths(day, -1),
    PageDown: addMonths(day, 1),
  };
  return targets[key] ?? null;
}

/** The part of an event that is on one day. */
export interface Piece {
  item: CalendarItem;
  /** Minutes on the user's clock since midnight. */
  from: number;
  to: number;
  startsBefore: boolean;
  endsAfter: boolean;
  /** Events at the same time stand side by side. */
  lane: number;
  lanes: number;
}

export interface DayPlan {
  /** Whole days, and events of 24 hours or more. */
  strip: Piece[];
  hours: Piece[];
}

/** Cuts the events at midnight on the user's clock and gives each day its pieces. */
export function planDays(items: CalendarItem[], days: string[], zone: string) {
  const plans = new Map<string, DayPlan>(days.map((day) => [day, { strip: [], hours: [] }]));
  for (const item of items) {
    const { first, last, from, to, isLong } = onClock(item, zone);
    for (const day of days) {
      if (day < first || day > last) continue;
      const startsBefore = day > first;
      const endsAfter = day < last;
      const start = startsBefore ? 0 : from;
      // When clocks go back, an event can end at an earlier clock time than it started.
      const end = Math.max(start, endsAfter ? FULL_DAY : to);
      const piece = { item, from: start, to: end, startsBefore, endsAfter, lane: 0, lanes: 1 };
      plans.get(day)?.[isLong ? 'strip' : 'hours'].push(piece);
    }
  }
  for (const { hours } of plans.values()) shareWidth(hours);
  return plans;
}

function onClock({ start, end }: CalendarItem, zone: string) {
  if (typeof start === 'string' || typeof end === 'string') {
    return { first: start as string, last: end as string, from: 0, to: FULL_DAY, isLong: true };
  }
  const [startsAt, endsAt] = [Date.parse(start.at), Date.parse(end.at)];
  const [startClock, endClock] = [wallClock(startsAt, zone), wallClock(endsAt, zone)];
  const minutes = (clock: string) => Number(clock.slice(11, 13)) * 60 + Number(clock.slice(14, 16));
  const first = startClock.slice(0, 10);
  let last = endClock.slice(0, 10);
  let to = minutes(endClock);
  if (to === 0 && last > first) {
    // It ends exactly at midnight, so it is not on the next day.
    last = addDays(last, -1);
    to = FULL_DAY;
  }
  return { first, last, from: minutes(startClock), to, isLong: endsAt - startsAt >= 86_400_000 };
}

/** Gives events that overlap on the screen a lane each. */
function shareWidth(pieces: Piece[]) {
  pieces.sort((a, b) => a.from - b.from || b.to - a.to);
  let group: Piece[] = [];
  let ends: number[] = []; // Where each lane is free again.
  const finish = () => group.forEach((piece) => (piece.lanes = ends.length));
  for (const piece of pieces) {
    if (ends.every((end) => end <= piece.from)) {
      finish();
      group = [];
      ends = [];
    }
    const free = ends.findIndex((end) => end <= piece.from);
    piece.lane = free === -1 ? ends.length : free;
    ends[piece.lane] = Math.max(piece.to, piece.from + SHORTEST);
    group.push(piece);
  }
  finish();
}

/**
 * The times of an event after the user drags it. It keeps its length and its own zone. Returns null
 * for a time that the clocks skip.
 */
export function moveTimes(
  { start, end }: Pick<CalendarItem, 'start' | 'end'>,
  days: number,
  minutes: number,
  zone: string,
): { start: Due; end: Due } | null {
  if (typeof start === 'string' || typeof end === 'string') {
    return { start: addDays(start as string, days), end: addDays(end as string, days) };
  }
  const startsAt = Date.parse(start.at);
  const clock = Date.parse(`${wallClock(startsAt, zone).replace(' ', 'T')}Z`);
  const wanted = new Date(clock + (days * FULL_DAY + minutes) * 60_000).toISOString();
  const moved = toInstant(wanted.slice(0, 10), wanted.slice(11, 16), zone);
  if (!moved) return null;
  const endsAt = Date.parse(moved) + Date.parse(end.at) - startsAt;
  return {
    start: { at: moved, zone: start.zone },
    end: { at: new Date(endsAt).toISOString(), zone: end.zone },
  };
}

/** How many minutes the clocks move on this day. Usually 0, and 60 when summer time starts. */
export function clockChange(day: string, zone: string): number {
  const midnight = (date: string) => {
    const utc = Date.parse(date);
    return utc - zoneOffset(utc - zoneOffset(utc, zone), zone);
  };
  const before = zoneOffset(midnight(day) - 1000, zone);
  return (zoneOffset(midnight(addDays(day, 1)) - 1000, zone) - before) / 60_000;
}

/** Browsers still use some old names of cities. */
const RENAMED: Record<string, string> = {
  Calcutta: 'Kolkata',
  Katmandu: 'Kathmandu',
  Kiev: 'Kyiv',
  Rangoon: 'Yangon',
  Saigon: 'Ho Chi Minh City',
};

/** The city of a zone, such as "New York". */
export function placeOf(zone: string): string {
  const city = (zone.split('/').at(-1) ?? zone).replaceAll('_', ' ');
  return RENAMED[city] ?? city;
}

/** Whether clocks in the zone of this moment show something else than the user's clock. */
export const isElsewhere = (moment: Due, zone: string): boolean =>
  typeof moment !== 'string' &&
  zoneOffset(Date.parse(moment.at), moment.zone) !== zoneOffset(Date.parse(moment.at), zone);

/** The time on a clock in the event's own zone. The day is named only if it is another one. */
export function ownTime(moment: Exclude<Due, string>, zone: string): string {
  const at = Date.parse(moment.at);
  const day = wallClock(at, moment.zone).slice(0, 10);
  const isOtherDay = day !== wallClock(at, zone).slice(0, 10);
  const time = formatTime(at, moment.zone);
  return isOtherDay ? `${showDay(day, { weekday: 'short' })} ${time}` : time;
}

const DAY = { weekday: 'short', day: 'numeric', month: 'short' } as const;

/** A moment on the user's clock, or a whole day. */
export function showMoment(moment: Due, zone: string): string {
  if (typeof moment === 'string') return showDay(moment, DAY);
  const at = Date.parse(moment.at);
  return `${showDay(wallClock(at, zone).slice(0, 10), DAY)}, ${formatTime(at, zone)}`;
}

/** When it takes place for the user, as short as possible. */
export function showTimes({ start, end }: Pick<CalendarItem, 'start' | 'end'>, zone: string) {
  const from = showMoment(start, zone);
  if (typeof start === 'string' || typeof end === 'string') {
    return start === end ? `${from}, all day` : `${from} – ${showMoment(end, zone)}`;
  }
  if (Date.parse(start.at) === Date.parse(end.at)) return from;
  const [startsAt, endsAt] = [Date.parse(start.at), Date.parse(end.at)];
  const isSameDay = wallClock(startsAt, zone).slice(0, 10) === wallClock(endsAt, zone).slice(0, 10);
  return `${from} – ${isSameDay ? formatTime(endsAt, zone) : showMoment(end, zone)}`;
}

export const WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;
const WEEKS = { 1: 'first', 2: 'second', 3: 'third', 4: 'fourth', [-1]: 'last' } as const;
const list = new Intl.ListFormat('en', { type: 'conjunction' });

/** The rule of a repeating event in words, such as "Every 2 weeks on Monday and Friday". */
export function showRepeat(event: Pick<CalendarEvent, 'start'>, repeat: Repeat): string {
  // The rule follows the calendar of the event's own zone.
  const start = typeof event.start === 'string' ? event.start : event.start.at.slice(0, 10);
  const weekday = showDay(start, { weekday: 'long' });
  const every =
    repeat.interval === 1 ? `Every ${repeat.every}` : `Every ${repeat.interval} ${repeat.every}s`;
  let on = '';
  if (repeat.every === 'week') {
    // 5 January 2026 is a Monday.
    const names = repeat.weekdays.map((name) =>
      showDay(addDays('2026-01-05', WEEKDAYS.indexOf(name)), { weekday: 'long' }),
    );
    on = ` on ${names.length ? list.format(names) : weekday}`;
  } else if (repeat.every === 'month') {
    on = repeat.week_of_month
      ? ` on the ${WEEKS[repeat.week_of_month]} ${weekday}`
      : ` on day ${Number(start.slice(8))}`;
  } else if (repeat.every === 'year') {
    on = ` on ${showDay(start, { day: 'numeric', month: 'long' })}`;
  }
  const date = { day: 'numeric', month: 'short', year: 'numeric' } as const;
  if (repeat.until) return `${every}${on}, until ${showDay(repeat.until, date)}`;
  return `${every}${on}${repeat.count ? `, ${repeat.count} times` : ''}`;
}

/** The first day of the week in the user's region, such as Sunday (0) in India. */
export function regionalWeekStart(language = navigator.language): number {
  type Weeks = { firstDay: number };
  const locale = new Intl.Locale(language) as { getWeekInfo?: () => Weeks; weekInfo?: Weeks };
  return ((locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 1) % 7;
}
