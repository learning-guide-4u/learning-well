import { expect, test } from 'vitest';
import { formatDue, isPast, toInstant } from '@/utils/dates';

test.each([
  ['2026-03-03', '17:00', 'Asia/Kolkata', '2026-03-03T11:30:00.000Z'],
  ['2026-03-03', '00:15', 'America/New_York', '2026-03-03T05:15:00.000Z'],
  // Summer time starts in Zurich on 29 March 2026 at 02:00.
  ['2026-03-29', '01:59', 'Europe/Zurich', '2026-03-29T00:59:00.000Z'],
  ['2026-03-29', '03:00', 'Europe/Zurich', '2026-03-29T01:00:00.000Z'],
  ['2026-03-29', '02:30', 'Europe/Zurich', null],
])('%s %s in %s is %s', (date, time, zone, instant) => {
  expect(toInstant(date, time, zone)).toBe(instant);
});

test('due dates are shown as people say them', () => {
  const now = new Date(2026, 2, 3, 12).getTime();
  expect(formatDue('2026-03-03', now)).toBe('Today');
  expect(formatDue('2026-03-04', now)).toBe('Tomorrow');
  expect(formatDue('2026-03-02', now)).toBe('Yesterday');
  expect(formatDue('2026-03-06', now)).toMatch(/Fri/);
  expect(formatDue('2025-12-31', now)).toMatch(/2025/);
  expect(isPast('2026-03-03', now)).toBe(false);
  expect(isPast('2026-03-02', now)).toBe(true);
});
