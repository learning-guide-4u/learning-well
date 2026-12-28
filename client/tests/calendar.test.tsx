import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type { CalendarEvent, CalendarItem, Due, Repeat } from '@/types/api';
import {
  clockChange,
  daysOf,
  isElsewhere,
  moveByKey,
  moveTimes,
  ownTime,
  placeOf,
  planDays,
  showRepeat,
  turnPage,
} from '@/utils/calendar';
import { localZone } from '@/utils/dates';
import {
  findProblems,
  followStart,
  newValues,
  toEvent,
  toEventChanges,
  toEventValues,
  toRepeat,
} from '@/utils/events';
import { alpha, startRecords } from './records';
import { BACKEND, errorAnswer, HEALTH_URL, server } from './server';
import { renderSignedIn } from './signedIn';

const INDIA = 'Asia/Kolkata';
const ZURICH = 'Europe/Zurich';
const at = (time: string, zone = INDIA): Due => ({ at: time, zone });

function makeItem(title: string, start: Due, end: Due, more: Partial<CalendarItem> = {}) {
  const day = typeof start === 'string' ? start : start.at.slice(0, 10);
  const texts = { title, location: '', notes: '' };
  return { event_id: title, day, start, end, exception: null, clashes: [], ...texts, ...more };
}

describe('dates', () => {
  test('a week starts on the chosen day', () => {
    expect(daysOf('week', '2026-03-04', 1)).toEqual([
      '2026-03-02',
      '2026-03-03',
      '2026-03-04',
      '2026-03-05',
      '2026-03-06',
      '2026-03-07',
      '2026-03-08',
    ]);
    expect(daysOf('week', '2026-03-04', 0)[0]).toBe('2026-03-01');
    expect(daysOf('week', '2026-03-04', 6)[0]).toBe('2026-02-28');
    expect(daysOf('week', '2026-03-01', 1).at(-1)).toBe('2026-03-01');
  });

  test('a month is shown in whole weeks', () => {
    const march = daysOf('month', '2026-03-31', 1);
    expect([march[0], march.at(-1), march.length]).toEqual(['2026-02-23', '2026-04-05', 42]);
    expect(daysOf('month', '2027-02-10', 1)).toHaveLength(28); // Exactly four weeks
    expect(daysOf('month', '2026-12-28', 1).at(-1)).toBe('2027-01-03');
  });

  test('pages and keys never skip a month or a day', () => {
    expect(turnPage('month', '2026-01-31', 1)).toBe('2026-02-28');
    expect(turnPage('month', '2024-03-31', -1)).toBe('2024-02-29');
    expect(turnPage('month', '2026-12-15', 1)).toBe('2027-01-15');
    expect(turnPage('week', '2026-03-29', 1)).toBe('2026-04-05');
    expect(moveByKey('ArrowDown', '2026-03-28', 1)).toBe('2026-04-04');
    expect(moveByKey('End', '2026-03-04', 0)).toBe('2026-03-07');
    expect(moveByKey('a', '2026-03-04', 1)).toBeNull();
  });

  test.each([
    ['2026-03-29', ZURICH, 60],
    ['2026-10-25', ZURICH, -60],
    ['2026-03-28', ZURICH, 0],
    ['2026-03-29', INDIA, 0],
    ['2026-10-04', 'Australia/Lord_Howe', 30],
    ['2026-09-06', 'America/Santiago', 60], // At midnight, so the day starts at 01:00.
  ])('the clocks on %s in %s move by %i minutes', (day, zone, minutes) => {
    expect(clockChange(day, zone)).toBe(minutes);
  });
});

describe('placing events', () => {
  const place = (item: CalendarItem, days: string[], zone = INDIA) => {
    const plans = planDays([item], days, zone);
    return days.map((day) => {
      const { strip = [], hours = [] } = plans.get(day) ?? {};
      return [...strip.map(() => 'strip'), ...hours.map(({ from, to }) => `${from}-${to}`)].join();
    });
  };

  test('a flight across midnight and zones continues on the next day', () => {
    const flight = makeItem(
      'Flight',
      at('2026-03-06T23:30:00+05:30'),
      at('2026-03-07T06:10:00+01:00', ZURICH),
    );
    const days = ['2026-03-05', '2026-03-06', '2026-03-07', '2026-03-08'];

    expect(place(flight, days)).toEqual(['', '1410-1440', '0-640', '']);
    expect(place(flight, days, ZURICH)).toEqual(['', '1140-1440', '0-370', '']);
  });

  test('an event that ends at midnight is not on the next day', () => {
    const party = makeItem(
      'Party',
      at('2026-03-06T20:00:00+05:30'),
      at('2026-03-07T00:00:00+05:30'),
    );
    expect(place(party, ['2026-03-06', '2026-03-07'])).toEqual(['1200-1440', '']);
  });

  test('whole days and long events are in the strip', () => {
    const days = ['2026-03-06', '2026-03-07', '2026-03-08'];
    expect(place(makeItem('Trip', '2026-03-06', '2026-03-07'), days)).toEqual([
      'strip',
      'strip',
      '',
    ]);
    const long = makeItem('Fair', at('2026-03-06T10:00:00+05:30'), at('2026-03-07T10:00:00+05:30'));
    expect(place(long, days)).toEqual(['strip', 'strip', '']);
  });

  test('an event while the clocks go back never has a negative length', () => {
    // 02:45 in summer time to 02:15 in winter time is half an hour.
    const event = makeItem(
      'Backup',
      at('2026-10-25T02:45:00+02:00', ZURICH),
      at('2026-10-25T02:15:00+01:00', ZURICH),
    );
    expect(place(event, ['2026-10-25'], ZURICH)).toEqual(['165-165']);
  });

  test('events at the same time share the width, and others do not', () => {
    const make = (title: string, from: string, to: string) =>
      makeItem(title, at(`2026-03-03T${from}:00+05:30`), at(`2026-03-03T${to}:00+05:30`));
    const items = [
      make('a', '10:00', '11:00'),
      make('b', '10:15', '11:15'),
      make('c', '11:00', '12:00'), // Fits below a, but still beside b.
      make('d', '14:00', '15:00'),
    ];
    const { hours = [] } = planDays(items, ['2026-03-03'], INDIA).get('2026-03-03') ?? {};

    expect(hours.map(({ item, lane, lanes }) => `${item.title} ${lane}/${lanes}`)).toEqual([
      'a 0/2',
      'b 1/2',
      'c 0/2',
      'd 0/1',
    ]);
  });
});

describe('words', () => {
  const rule: Repeat = {
    every: 'week',
    interval: 1,
    weekdays: [],
    week_of_month: null,
    until: null,
    count: null,
  };

  test.each<[Partial<Repeat>, RegExp]>([
    [{}, /^Every week on Monday$/],
    [{ interval: 2, weekdays: ['mon', 'fri'] }, /^Every 2 weeks on Monday and Friday$/],
    [{ every: 'day', count: 5 }, /^Every day, 5 times$/],
    [{ every: 'month', week_of_month: -1 }, /^Every month on the last Monday$/],
    [{ every: 'month' }, /^Every month on day 30$/],
    [{ every: 'year', until: '2030-01-01' }, /^Every year on .*30.*, until .*2030$/],
  ])('describes the rule %o', (part, words) => {
    // It is already Tuesday in India, but the rule follows Zurich.
    const start = at('2026-03-30T23:00:00+02:00', ZURICH);
    expect(showRepeat({ start }, { ...rule, ...part })).toMatch(words);
  });

  test('the own time is given only if the clocks there differ', () => {
    const landing = { at: '2026-03-07T00:10:00+01:00', zone: ZURICH };
    expect(isElsewhere(landing, INDIA)).toBe(true);
    expect(isElsewhere(landing, 'Europe/Paris')).toBe(false);
    expect(ownTime(landing, INDIA)).toMatch(/^\D*0?0:10|^12:10/);
    expect(ownTime(landing, 'America/New_York')).toMatch(/^Sat/); // Still Friday there
    expect(placeOf('Asia/Calcutta')).toBe('Kolkata');
    expect(placeOf('America/New_York')).toBe('New York');
  });
});

describe('form values', () => {
  const values = { ...newValues('2026-03-04'), title: 'Visit', zone: ZURICH };
  const problemsOf = (part: Partial<typeof values>) => [
    ...findProblems({ ...values, ...part }).keys(),
  ];

  test('finds what is wrong', () => {
    expect(problemsOf({})).toEqual([]);
    expect(problemsOf({ title: ' ', startDate: '' })).toEqual(['title', 'startDate']);
    expect(problemsOf({ endTime: '08:00' })).toEqual(['endDate']);
    // 09:00 in Zurich is after 10:00 in India, although the clock shows an earlier time.
    expect(problemsOf({ endZone: INDIA })).toEqual(['endDate']);
    const night = { startDate: '2026-03-29', startTime: '02:30', endDate: '2026-03-29' };
    expect(problemsOf(night)).toEqual(['startTime']);
    expect(problemsOf({ every: 'day', interval: '0', ends: 'day', until: '2026-03-03' })).toEqual([
      'interval',
      'until',
    ]);
    expect(problemsOf({ isAllDay: true, startTime: '', endTime: '' })).toEqual([]);
  });

  test('makes the rule that the user described', () => {
    const rule = (part: Partial<typeof values>) => toRepeat({ ...values, ...part });
    expect(rule({})).toBeNull();
    // The day of the start, a Wednesday, always belongs to it.
    expect(rule({ every: 'week', weekdays: ['fri', 'mon'] })?.weekdays).toEqual([
      'mon',
      'wed',
      'fri',
    ]);
    expect(rule({ every: 'month', monthly: 'nth' })?.week_of_month).toBe(1);
    const last = { startDate: '2026-03-25', monthly: 'last' } as const;
    expect(rule({ every: 'month', ...last })?.week_of_month).toBe(-1);
    // The 29th can only be the fifth Sunday, which is the last. The 4th cannot be a last one.
    expect(rule({ every: 'month', startDate: '2026-03-29', monthly: 'nth' })?.week_of_month).toBe(
      -1,
    );
    expect(rule({ every: 'month', monthly: 'last' })?.week_of_month).toBe(1);
    expect(rule({ every: 'day', ends: 'count', count: '5' })).toMatchObject({
      count: 5,
      until: null,
    });
  });

  test('sends only what changed, and the rule only if the user changed it', () => {
    const weekly = { ...values, every: 'week' } as const;
    expect(toEventChanges(weekly, weekly)).toEqual({});
    expect(toEventChanges({ ...weekly, title: 'Trip' }, weekly)).toEqual({ title: 'Trip' });
    // On another weekday, the backend moves the rule along.
    const moved = { ...weekly, startDate: '2026-03-05', endDate: '2026-03-05' };
    expect(Object.keys(toEventChanges(moved, weekly))).toEqual(['start', 'end']);
    expect(Object.keys(toEventChanges({ ...weekly, interval: '2' }, weekly))).toEqual(['repeat']);
  });

  test('a flight keeps its two zones', () => {
    const start = at('2026-03-06T23:30:00+05:30');
    const end = at('2026-03-07T06:10:00+01:00', ZURICH);
    const item = makeItem('Flight', start, end);
    const event = { ...item, attendees: [], project_id: null, repeat: null };
    const read = toEventValues(event as unknown as CalendarEvent, item);
    expect(read).toMatchObject({ startTime: '23:30', endTime: '06:10', endZone: ZURICH });
    const sent = toEvent(read);
    expect(new Date((sent.end as { at: string }).at)).toEqual(
      new Date('2026-03-07T06:10:00+01:00'),
    );
  });

  test('the end follows the start, also over midnight', () => {
    expect(followStart(values, '2026-03-05', '23:30')).toEqual({
      endDate: '2026-03-06',
      endTime: '00:30',
    });
    expect(followStart(values, '', '09:00')).toBeNull();
  });

  test('a dragged event keeps its length and zone', () => {
    const start = at('2026-03-28T10:00:00+01:00', ZURICH);
    const end = at('2026-03-28T11:30:00+01:00', ZURICH);
    // One day later, summer time has started. The clock still shows 10:15.
    expect(moveTimes({ start, end }, 1, 15, ZURICH)).toEqual({
      start: { at: '2026-03-29T08:15:00.000Z', zone: ZURICH },
      end: { at: '2026-03-29T09:45:00.000Z', zone: ZURICH },
    });
    expect(moveTimes({ start, end }, 1, -450, ZURICH)).toBeNull(); // 02:30 does not exist.
    expect(moveTimes({ start: '2026-03-06', end: '2026-03-07' }, 3, 0, INDIA)).toEqual({
      start: '2026-03-09',
      end: '2026-03-10',
    });
  });
});

describe('screen', () => {
  // On any computer, noon in its own zone is on the right day.
  const noon = (day: string, hour = 12) => ({
    at: new Date(`${day}T${hour}:00:00`).toISOString(),
    zone: localZone(),
  });
  const saved = {
    version: 1,
    created_at: '2026-01-01T09:00:00Z',
    updated_at: '2026-01-01T09:00:00Z',
  };
  const weekly: CalendarEvent = {
    ...saved,
    kind: 'event',
    id: 'e-weekly',
    title: 'Helio weekly',
    start: noon('2026-03-04'),
    end: noon('2026-03-04', 13),
    location: 'Room 4',
    attendees: ['Neha'],
    project_id: alpha.id,
    notes: '',
    repeat: {
      every: 'week',
      interval: 1,
      weekdays: [],
      week_of_month: null,
      until: null,
      count: null,
    },
    exceptions: [
      {
        day: '2026-03-25',
        skipped: true,
        start: null,
        end: null,
        title: null,
        location: null,
        notes: null,
        reason: 'travel',
      },
    ],
  };
  const lunch = { ...weekly, id: 'e-lunch', title: 'Lunch', repeat: null, exceptions: [] };
  const items = [
    makeItem('Helio weekly', weekly.start, weekly.end, {
      event_id: weekly.id,
      day: '2026-03-04',
      location: 'Room 4',
      clashes: [1],
    }),
    makeItem('Lunch', weekly.start, weekly.end, {
      event_id: lunch.id,
      day: '2026-03-04',
      clashes: [0],
    }),
  ];
  const TOTAL = '2 events · 2 with a clash';
  const ranges: string[] = [];
  const sent: Record<string, unknown>[] = [];
  const undone: string[] = [];
  const isSaved = ({ preview }: Record<string, unknown>) => !preview;

  beforeEach(() => {
    for (const log of [ranges, sent, undone]) log.length = 0;
    localStorage.setItem('lumi.week-start', '1');
    startRecords([alpha]);
    server.use(
      http.get(`${BACKEND}/api/v1/calendar`, ({ request }) => {
        const query = new URL(request.url).searchParams;
        ranges.push(`${query.get('first')} ${query.get('last')}`);
        const isInside =
          `${query.get('first')}` <= '2026-03-04' && `${query.get('last')}` >= '2026-03-04';
        return HttpResponse.json(
          isInside ? { items, events: [weekly, lunch] } : { items: [], events: [] },
        );
      }),
      http.get(`${BACKEND}/api/v1/calendar/:id`, () =>
        HttpResponse.json({
          event: weekly,
          shift: { day: '2026-04-01', start: '2026-04-01T14:00:00+05:30', zones: [ZURICH] },
        }),
      ),
      http.post(`${BACKEND}/api/v1/calendar`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        sent.push(body);
        const event = { ...lunch, ...(body.event as object), id: 'e-new' };
        return HttpResponse.json({ ...nothing, event });
      }),
      http.patch(`${BACKEND}/api/v1/calendar/:id`, async ({ request }) => {
        sent.push((await request.json()) as Record<string, unknown>);
        const { start, end } = lunch;
        const clash = { day: '2026-03-04', event_id: lunch.id, title: 'Lunch', start, end };
        return HttpResponse.json({
          ...nothing,
          event: { ...weekly, version: 2 },
          clashes: [clash],
        });
      }),
      http.post(`${BACKEND}/api/v1/calendar/phrase`, async ({ request }) => {
        const { text } = (await request.json()) as { text: string };
        if (text !== 'every wednesday noon') {
          return errorAnswer(422, 'invalid_input', 'Try “next Friday 5pm”.');
        }
        const { start, end, repeat } = weekly;
        return HttpResponse.json({ start, end, repeat, title: '', note: '', other: null });
      }),
      http.post(`${BACKEND}/api/v1/records/:id/versions/:number/restore`, ({ params }) => {
        undone.push(`${params.id} ${params.number}`);
        return HttpResponse.json({ record: weekly });
      }),
    );
  });

  const nothing = { event: null, new_event: null, dropped: [], clashes: [] };
  const button = (name: string | RegExp) => screen.getByRole('button', { name });
  const WEEK = '/calendar?view=week&day=2026-03-04';
  const openWeekly = '&event=e-weekly&at=2026-03-04';

  const dayButton = (name: RegExp) => screen.getByRole('button', { name });

  test('a week shows its events, repeats and clashes, and the details of one', async () => {
    const { user } = renderSignedIn('/calendar?view=week&day=2026-03-04');

    expect(await screen.findByText(TOTAL)).toBeInTheDocument();
    expect(ranges).toEqual(['2026-03-02 2026-03-08']);
    const chip = dayButton(/^Clashes: ?Helio weekly, repeats/);
    expect(dayButton(/4 March 2026|March 4, 2026/)).toHaveAccessibleName(
      /2 events, 2 with a clash/,
    );

    await user.click(chip);
    const panel = await screen.findByRole('dialog', { name: 'Helio weekly' });
    expect(panel).toHaveTextContent('Every week on Wednesday');
    expect(panel).toHaveTextContent('ProjectAlpha');
    expect(within(panel).getByText('Lunch')).toBeInTheDocument();
    expect(panel).toHaveTextContent('Skipped (travel)');
    expect(await within(panel).findByText(/because the clocks change in Zurich/)).toBeVisible();

    await user.click(within(panel).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(chip).toHaveFocus();
  });

  test('the keys move by day and week, also to another page, and Enter opens the day', async () => {
    const { user } = renderSignedIn('/calendar?view=week&day=2026-03-07');
    await screen.findByText(TOTAL);
    const focused = () => document.activeElement?.getAttribute('data-day');

    dayButton(/7 March 2026|March 7, 2026/).focus();
    await user.keyboard('{ArrowRight}');
    expect(focused()).toBe('2026-03-08');
    await user.keyboard('{ArrowRight}');
    expect(focused()).toBe('2026-03-09');
    expect(await screen.findByText('No events here')).toBeInTheDocument();
    await user.keyboard('{ArrowUp}{Home}{ArrowRight}{ArrowRight}');
    expect(focused()).toBe('2026-03-04');
    await user.tab();
    expect(document.activeElement).toHaveTextContent('Helio weekly');

    await user.keyboard('{ArrowUp}{ArrowDown}{Enter}');
    expect(screen.getByRole('radio', { name: 'day' })).toBeChecked();
    expect(screen.getAllByRole('gridcell')).toHaveLength(1);
  });

  test('a month shows whole weeks from the chosen weekday', async () => {
    const { user } = renderSignedIn('/calendar?view=month&day=2026-03-04');
    await screen.findByText(TOTAL);
    expect(ranges.at(-1)).toBe('2026-02-23 2026-04-05');

    await user.selectOptions(screen.getByLabelText('Week starts on'), 'Sunday');
    await waitFor(() => expect(ranges.at(-1)).toBe('2026-03-01 2026-04-04'));
    expect(localStorage.getItem('lumi.week-start')).toBe('0');

    await user.click(screen.getByRole('button', { name: 'Next month' }));
    expect(screen.getByRole('heading', { name: /April 2026/ })).toBeInTheDocument();
  });

  test('a wrong address shows today instead', async () => {
    renderSignedIn('/calendar?view=year&day=2026-02-30');
    await waitFor(() => expect(ranges).toHaveLength(1));
    expect(document.querySelector('[data-day][tabindex="0"]')).toHaveAttribute('aria-current');
  });

  test('says what is wrong and can try again', async () => {
    server.use(
      http.get(`${BACKEND}/api/v1/calendar`, () => errorAnswer(500, 'internal', 'See the log.'), {
        once: true,
      }),
    );
    const { user } = renderSignedIn('/calendar?view=week&day=2026-03-04');

    expect(await screen.findByText('Could not load the calendar')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(TOTAL)).toBeInTheDocument();
  });

  test('keeps showing the calendar when the backend stops', async () => {
    const { user } = renderSignedIn('/calendar?view=week&day=2026-03-04');
    await screen.findByText(TOTAL);

    server.use(http.get(HEALTH_URL, () => HttpResponse.error()));
    await user.click(screen.getByRole('button', { name: /^Connected/ }));
    await user.click(screen.getByRole('button', { name: 'Check now' }));
    await user.click(screen.getByRole('button', { name: 'Check now' }));
    expect(await screen.findByText(/^Showing the calendar from/)).toBeInTheDocument();
    expect(dayButton(/^Clashes: ?Helio weekly/)).toBeInTheDocument();
  });

  test('a time in words is shown before it is used, and then saved', async () => {
    const { user } = renderSignedIn(WEEK);
    await screen.findByText(TOTAL);
    await user.keyboard('n');
    expect(await screen.findByLabelText(/^Title/)).toHaveFocus();
    await user.type(screen.getByLabelText(/^Title/), 'Yoga');
    const box = screen.getByLabelText('When (type it in words)');

    await user.type(box, 'sometime');
    expect(await screen.findByText('Try “next Friday 5pm”.')).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, 'every wednesday noon');
    expect(await screen.findByText(/^Understood as/)).toHaveTextContent('Every week on Wednesday');
    await user.click(button('Save event'));
    expect(screen.getByText('Choose “Looks right”, or clear this box')).toBeInTheDocument();
    expect(sent.filter(isSaved)).toEqual([]);

    await user.click(button('Looks right'));
    expect(screen.getByLabelText('Starts at')).toHaveValue('12:00');
    await user.click(screen.getByRole('checkbox', { name: 'Friday' }));
    expect(screen.getByText(/^Every week on Wednesday and Friday\./)).toBeInTheDocument();
    await user.click(button('Save event'));

    expect(await screen.findByText('Event saved')).toBeInTheDocument();
    expect(sent.filter(isSaved)).toHaveLength(1);
    expect(sent.find(isSaved)?.event).toMatchObject({
      title: 'Yoga',
      start: { at: weekly.start.at },
      repeat: { every: 'week', weekdays: ['wed', 'fri'] },
    });
  });

  test('a repeating event asks which ones change, names a clash and can be undone', async () => {
    const { user } = renderSignedIn(WEEK + openWeekly);
    await user.click(await screen.findByRole('button', { name: 'Edit' }));
    expect(button('Save event')).toBeDisabled();
    fireEvent.change(await screen.findByLabelText('Starts at'), { target: { value: '15:00' } });
    expect(screen.getByLabelText('Ends at')).toHaveValue('16:00');
    expect(await screen.findByText(/Clashes with Lunch on/)).toBeInTheDocument();

    await user.click(button('Save event'));
    const question = await screen.findByRole('dialog', { name: 'Edit repeating event' });
    // From the first one on, "following" would be the same as "all".
    expect(within(question).getAllByRole('radio')).toHaveLength(2);
    await user.type(within(question).getByLabelText('Reason (optional)'), 'Holiday');
    await user.click(within(question).getByRole('button', { name: 'Apply' }));

    expect(await screen.findByText('Event saved')).toBeInTheDocument();
    const [saved] = sent.filter(isSaved);
    expect(saved).toMatchObject({ scope: 'this', day: '2026-03-04', base_version: 1 });
    expect(Object.keys(saved?.changes as object)).toEqual(['start', 'end', 'reason']);

    const undo = screen.getAllByRole('button', { name: 'Undo' }).at(-1); // In the message
    await user.click(undo as HTMLElement);
    await waitFor(() => expect(undone).toEqual(['e-weekly 1']));
  });

  test('what all events share cannot change for only one, and Cancel changes nothing', async () => {
    const { user } = renderSignedIn(WEEK + openWeekly);
    await user.click(await screen.findByRole('button', { name: 'Edit' }));
    await user.click(await screen.findByRole('button', { name: 'Change the repeat' }));
    fireEvent.change(screen.getByLabelText('Weeks apart'), { target: { value: '2' } });
    await user.click(button('Save event'));

    expect(await screen.findByRole('radio', { name: /^Only this event/ })).toBeDisabled();
    expect(screen.getByRole('radio', { name: /^All events/ })).toBeChecked();
    const question = screen.getByRole('dialog', { name: 'Edit repeating event' });
    await user.click(within(question).getByRole('button', { name: 'Cancel' }));
    expect(sent.filter(isSaved)).toEqual([]);
    expect(screen.getByLabelText('Weeks apart')).toHaveValue(2); // Still there
  });

  test('an exception goes back to normal without a question', async () => {
    const { user } = renderSignedIn(WEEK + openWeekly);
    await user.click(await screen.findByRole('button', { name: /^Undo the exception on/ }));

    expect(await screen.findByText('Back to normal')).toBeInTheDocument();
    expect(sent).toMatchObject([{ action: 'undo', scope: 'this', day: '2026-03-25' }]);
  });

  test('unsaved text survives closing the form', async () => {
    const { user } = renderSignedIn(`${WEEK}&event=new`);
    await user.type(await screen.findByLabelText(/^Title/), 'Dentist');
    await user.click(button('Close'));
    await user.click(button('New event'));

    expect(screen.getByLabelText(/^Title/)).toHaveValue('Dentist');
    expect(screen.getByText(/Your unsaved changes are back/)).toBeInTheDocument();
    await user.click(button('Cancel'));
    await user.click(button('New event'));
    expect(screen.getByLabelText(/^Title/)).toHaveValue('');
  });

  test('after a change elsewhere, only the own fields are sent again', async () => {
    const theirs = { ...weekly, title: 'Helio daily', version: 4 };
    let tries = 0;
    server.use(
      http.patch(`${BACKEND}/api/v1/calendar/:id`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        if (body.preview) return HttpResponse.json(nothing);
        sent.push(body);
        tries += 1;
        if (tries > 1) return HttpResponse.json({ ...nothing, event: { ...theirs, version: 5 } });
        const conflict = {
          mine: weekly,
          theirs,
          fields: ['title'],
          combined: null,
          lines_to_check: [],
        };
        const error = {
          code: 'changed_elsewhere',
          message: 'It changed.',
          fields: [],
          run_id: null,
          conflict,
        };
        return HttpResponse.json({ error }, { status: 409 });
      }),
    );
    const { user } = renderSignedIn(`${WEEK}&event=e-lunch&at=2026-03-04&edit=yes`);
    await user.type(await screen.findByLabelText(/^Title/), ' break');
    await user.click(button('Save event'));
    await user.click(await screen.findByRole('button', { name: 'Keep mine' }));

    expect(await screen.findByText('Event saved')).toBeInTheDocument();
    expect(sent).toMatchObject([
      { base_version: 1, changes: { title: 'Lunch break' } },
      { base_version: 4, changes: { title: 'Lunch break' } },
    ]);
  });

  test('dragging moves an event, and a click still opens it', async () => {
    const { user } = renderSignedIn('/calendar?view=month&day=2026-03-04');
    await screen.findByText(TOTAL);
    const target = () => document.querySelector('[role="gridcell"][data-date="2026-03-06"]');
    document.elementFromPoint = () => target();
    const chip = screen.getByRole('button', { name: /^Clashes: ?Lunch/ });

    fireEvent.pointerDown(chip, { button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerMove(window, { clientX: 90, clientY: 0 });
    expect(target()).toHaveTextContent('Lunch');
    fireEvent.pointerUp(window);
    expect(await screen.findByText('Event saved')).toBeInTheDocument();
    const { start } = sent.find(isSaved)?.changes as { start: { at: string } };
    expect(new Date(start.at)).toEqual(new Date('2026-03-06T12:00:00'));

    await user.click(screen.getByRole('button', { name: /^Clashes: ?Lunch/ }));
    expect(await screen.findByRole('dialog', { name: 'Lunch' })).toBeInTheDocument();
  });

  test('the form has no accessibility problems', async () => {
    const { container } = renderSignedIn(`${WEEK}&event=new`);
    fireEvent.change(await screen.findByLabelText('Repeat'), { target: { value: 'week' } });
    const rules = { 'color-contrast': { enabled: false } }; // Needs a real browser.
    expect((await axe.run(container, { rules })).violations).toEqual([]);
  });

  test.each(['day', 'week', 'month'])('the %s view has no accessibility problems', async (view) => {
    const { container } = renderSignedIn(`/calendar?view=${view}&day=2026-03-04`);
    await screen.findByText(TOTAL);
    const rules = { 'color-contrast': { enabled: false } }; // Needs a real browser.
    expect((await axe.run(container, { rules })).violations).toEqual([]);
  });
});
