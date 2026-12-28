import type { CalendarEvent, CalendarItem, Due, EventChanges, Repeat, Weekday } from '@/types/api';
import { WEEKDAYS, weekdayOf } from './calendar';
import { addDays, localZone, today, toInstant, wallClock } from './dates';

const HOUR_MS = 3_600_000;

/** What the user types. Dates and times are in parts, as on a clock in their zone. */
export interface EventValues {
  title: string;
  isAllDay: boolean;
  startDate: string;
  startTime: string;
  endDate: string;
  endTime: string;
  zone: string;
  /** Empty if it is the same zone, which is usual. A flight ends in another one. */
  endZone: string;
  every: '' | Repeat['every'];
  interval: string;
  /** Other days of a weekly event. The weekday of the start always belongs to it. */
  weekdays: Weekday[];
  monthly: 'day' | 'nth' | 'last';
  ends: 'never' | 'day' | 'count';
  until: string;
  count: string;
  location: string;
  /** Separated by commas. */
  people: string;
  project_id: string;
  notes: string;
}

const SKIPPED = 'The clocks change here, so this time does not exist on that day';
const isNumber = (text: string, most: number) => /^\d+$/.test(text) && +text >= 1 && +text <= most;

/** What must be true, and what to say if it is not. Only the first problem of a field is shown. */
const RULES: [keyof EventValues, string, (values: EventValues) => boolean][] = [
  ['title', 'Enter a title', (v) => v.title.trim() !== ''],
  ['title', 'Use up to 200 characters', (v) => v.title.length <= 200],
  ['startDate', 'Choose a date', (v) => v.startDate !== ''],
  ['endDate', 'Choose a date', (v) => v.endDate !== ''],
  ['startTime', 'Choose a time, or “All day”', (v) => v.isAllDay || v.startTime !== ''],
  ['endTime', 'Choose a time, or “All day”', (v) => v.isAllDay || v.endTime !== ''],
  ['startTime', SKIPPED, (v) => !hasTimes(v) || startOf(v) !== null],
  ['endTime', SKIPPED, (v) => !hasTimes(v) || endOf(v) !== null],
  ['endDate', 'The end must not be before the start', isInOrder],
  ['interval', 'Enter a number from 1 to 999', (v) => !v.every || isNumber(v.interval, 999)],
  [
    'until',
    'Choose a day that is not before the start',
    (v) => !v.every || v.ends !== 'day' || (v.until !== '' && v.until >= v.startDate),
  ],
  [
    'count',
    'Enter a number from 1 to 9999',
    (v) => !v.every || v.ends !== 'count' || isNumber(v.count, 9999),
  ],
  ['location', 'Use up to 500 characters', (v) => v.location.length <= 500],
  ['notes', 'Use up to 5000 characters', (v) => v.notes.length <= 5000],
];

export function findProblems(values: EventValues): Map<keyof EventValues, string> {
  const problems = new Map<keyof EventValues, string>();
  for (const [field, message, isRight] of RULES) {
    if (!problems.has(field) && !isRight(values)) problems.set(field, message);
  }
  return problems;
}

const hasTimes = (v: EventValues) =>
  !v.isAllDay && Boolean(v.startDate && v.startTime && v.endDate && v.endTime);
const startOf = (v: EventValues) => toInstant(v.startDate, v.startTime, v.zone);
const endOf = (v: EventValues) => toInstant(v.endDate, v.endTime, v.endZone || v.zone);

function isInOrder(v: EventValues): boolean {
  const [start, end] = hasTimes(v) ? [startOf(v), endOf(v)] : [v.startDate, v.endDate];
  return !start || !end || start <= end;
}

type Times = Pick<
  EventValues,
  'isAllDay' | 'startDate' | 'startTime' | 'endDate' | 'endTime' | 'zone' | 'endZone'
>;

/** Splits a start and an end into the parts of the form. */
export function toTimes(start: Due, end: Due): Times {
  if (typeof start === 'string' || typeof end === 'string') {
    // The times are ready for the user who then turns "All day" off.
    const usual = { startTime: '09:00', endTime: '10:00', zone: localZone(), endZone: '' };
    return { ...usual, isAllDay: true, startDate: start as string, endDate: end as string };
  }
  const [from, to] = [clockOf(start), clockOf(end)];
  return {
    isAllDay: false,
    startDate: from.slice(0, 10),
    startTime: from.slice(11, 16),
    endDate: to.slice(0, 10),
    endTime: to.slice(11, 16),
    zone: start.zone,
    endZone: end.zone === start.zone ? '' : end.zone,
  };
}

const clockOf = ({ at, zone }: Exclude<Due, string>) => wallClock(Date.parse(at), zone);

/** The parts of a rule. Without one, they are ready for the user who then chooses to repeat. */
export function toRule(repeat: Repeat | null, startDate: string) {
  const own = WEEKDAYS[(weekdayOf(startDate) + 6) % 7];
  const week = repeat?.week_of_month;
  return {
    every: repeat?.every ?? '',
    interval: String(repeat?.interval ?? 1),
    weekdays: repeat?.weekdays.filter((day) => day !== own) ?? [],
    monthly: week === -1 ? 'last' : week ? 'nth' : 'day',
    ends: repeat?.until ? 'day' : repeat?.count ? 'count' : 'never',
    until: repeat?.until ?? '',
    count: String(repeat?.count ?? 10),
  } satisfies Partial<EventValues>;
}

/** An empty form for a day, from the next full hour if it is today. */
export function newValues(day: string, now = Date.now()): EventValues {
  const zone = localZone();
  const next = Math.ceil((now + 1) / HOUR_MS) * HOUR_MS;
  const isToday = day === today(now) && today(next) === day;
  const start = isToday ? { at: new Date(next).toISOString(), zone } : null;
  const end = start && { at: new Date(next + HOUR_MS).toISOString(), zone };
  const times =
    start && end
      ? toTimes(start, end)
      : { ...toTimes(day, day), isAllDay: false, zone, endZone: '' };
  return {
    title: '',
    ...times,
    ...toRule(null, day),
    location: '',
    people: '',
    project_id: '',
    notes: '',
  };
}

/** The form for one time of an event. What is different at that time is already in the item. */
export function toEventValues(event: CalendarEvent, item: CalendarItem): EventValues {
  const times = toTimes(item.start, item.end);
  return {
    title: item.title,
    ...times,
    ...toRule(event.repeat, times.startDate),
    location: item.location,
    people: event.attendees.join(', '),
    project_id: event.project_id ?? '',
    notes: item.notes,
  };
}

/** Which weeks of its month the weekday of this day can name. The fifth is always the last. */
export function weeksOf(day: string): { nth: 1 | 2 | 3 | 4 | null; isLast: boolean } {
  const number = Math.ceil(Number(day.slice(8)) / 7);
  return {
    nth: number < 5 ? (number as 1 | 2 | 3 | 4) : null,
    isLast: addDays(day, 7).slice(0, 7) !== day.slice(0, 7),
  };
}

/** The chosen kind of month rule, or the nearest one that the date allows. */
export function monthlyOf({ monthly, startDate }: EventValues): EventValues['monthly'] {
  const { nth, isLast } = weeksOf(startDate);
  if (monthly === 'last' && !isLast) return 'nth';
  return monthly === 'nth' && nth === null ? 'last' : monthly;
}

export function toRepeat(v: EventValues): Repeat | null {
  if (!v.every || !v.startDate) return null;
  const own = WEEKDAYS[(weekdayOf(v.startDate) + 6) % 7];
  const monthly = v.every === 'month' ? monthlyOf(v) : 'day';
  return {
    every: v.every,
    interval: Number(v.interval),
    weekdays:
      v.every === 'week' ? WEEKDAYS.filter((day) => day === own || v.weekdays.includes(day)) : [],
    week_of_month: monthly === 'day' ? null : monthly === 'last' ? -1 : weeksOf(v.startDate).nth,
    until: v.ends === 'day' ? v.until : null,
    count: v.ends === 'count' ? Number(v.count) : null,
  };
}

const toPeople = (text: string) =>
  text
    .split(',')
    .map((name) => name.trim())
    .filter(Boolean);

const isSame = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);

/** Everything in the form, for a new event. */
export function toEvent(v: EventValues): EventChanges {
  return {
    title: v.title,
    start: v.isAllDay ? v.startDate : { at: startOf(v) ?? '', zone: v.zone },
    end: v.isAllDay ? v.endDate : { at: endOf(v) ?? '', zone: v.endZone || v.zone },
    location: v.location,
    attendees: toPeople(v.people),
    project_id: v.project_id || null,
    notes: v.notes,
    repeat: toRepeat(v),
  };
}

/** The fields that differ from the saved ones. A start and an end are always sent together. */
export function toEventChanges(values: EventValues, saved: EventValues): EventChanges {
  const [now, before] = [toEvent(values), toEvent(saved)];
  const isMoved = !isSame([now.start, now.end], [before.start, before.end]);
  // Another day gives a weekly event another weekday. The backend moves the rule itself.
  const wasChosen = !isSame(toRepeat({ ...values, startDate: saved.startDate }), before.repeat);
  return Object.fromEntries(
    Object.entries(now).filter(([name, value]) => {
      if (name === 'start' || name === 'end') return isMoved;
      if (name === 'repeat') return wasChosen;
      return !isSame(value, before[name as keyof EventChanges]);
    }),
  );
}

/** Moves the end with the start, so that the event keeps its length on the clock. */
export function followStart(before: EventValues, startDate: string, startTime: string) {
  const read = (date: string, time: string) => Date.parse(`${date}T${time || '00:00'}Z`);
  const by = read(startDate, startTime) - read(before.startDate, before.startTime);
  const end = read(before.endDate, before.endTime);
  if (Number.isNaN(by) || Number.isNaN(end)) return null;
  const moved = new Date(end + by).toISOString();
  return { endDate: moved.slice(0, 10), endTime: moved.slice(11, 16) };
}
