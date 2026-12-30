import { useState, type PointerEvent } from 'react';
import type { CostReport } from '@/types/monitoring';
import { showDay } from '@/utils/dates';
import { showRange, usd } from '@/utils/monitoring';
import styles from './Monitoring.module.scss';

const nameOf = (day: string) => showDay(day, { day: 'numeric', month: 'short' });

/** The next round number above the highest amount, so that the axis is easy to read. */
function roundUp(amount: number): number {
  const size = 10 ** Math.floor(Math.log10(amount));
  return (([1, 2, 2.5, 5, 10].find((n) => n * size >= amount) ?? 10) * size) as number;
}

/**
 * What the month has cost until each day: a line for the past, and a range for the days to come.
 * The text above says the same, and so does the table below.
 */
export function CostChart({ report }: { report: CostReport }) {
  const { days, course, budget, end, so_far: soFar } = report;
  const [pointed, setPointed] = useState<number | null>(null);

  // The sum until each day. The range starts today, and today's line ends where it begins.
  const past = days.reduce<number[]>(
    (sums, { usd: cost }) => [...sums, (sums.at(-1) ?? 0) + cost],
    [],
  );
  const future = course.slice(1); // The first is today, which the line shows already.
  const dates = [...days.map(({ day }) => day), ...future.map(({ day }) => day)];
  const highest = Math.max(soFar, end?.high ?? 0, budget);
  const top = highest > 0 ? roundUp(highest) : 1;
  const last = Math.max(1, dates.length - 1);
  const x = (index: number) => (100 * index) / last;
  const y = (amount: number) => 100 - (100 * amount) / top;
  const now = past.length - 1;
  const middle = [soFar, ...future.map(({ sum }) => sum.middle)];
  const band = [
    ...[soFar, ...future.map(({ sum }) => sum.high)].map((sum, i) => [x(now + i), y(sum)]),
    ...[soFar, ...future.map(({ sum }) => sum.low)].map((sum, i) => [x(now + i), y(sum)]).reverse(),
  ];
  const describe = (index: number) => {
    const sum = future[index - past.length]?.sum;
    return sum
      ? `${nameOf(dates[index] ?? '')}: probably ${showRange(sum)}`
      : `${nameOf(dates[index] ?? '')}: ${usd(past[index] ?? 0)}, of this ${usd(days[index]?.usd ?? 0)} on that day`;
  };

  function point(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const index = Math.round((last * (event.clientX - box.left)) / box.width);
    setPointed(Math.min(Math.max(0, index), dates.length - 1));
  }

  return (
    <figure className={styles.card}>
      <figcaption>
        <h2>Cost of this month (USD)</h2>
        <p>
          {soFar > 0 ? `${usd(soFar)} until today. ` : 'Nothing was spent this month. '}
          {end && future.length > 0 && `The month will probably end between ${showRange(end)}. `}
          {budget > 0 && `Your budget is ${usd(budget)}.`}
        </p>
      </figcaption>
      <ul className={styles.legend}>
        <li data-mark="line">Spent</li>
        {end && future.length > 0 && <li data-mark="band">Forecast, 8 of 10 results</li>}
        {budget > 0 && <li data-mark="budget">Budget</li>}
      </ul>
      <div className={styles.plot} aria-hidden="true">
        <span>{usd(top)}</span>
        <span>{usd(top / 2)}</span>
        <span>$0</span>
        <div onPointerMove={point} onPointerDown={point} onPointerLeave={() => setPointed(null)}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            <line className={styles.grid} x1="0" x2="100" y1="50" y2="50" />
            {future.length > 0 && (
              <>
                <polygon points={band.map((point) => point.join()).join(' ')} />
                <polyline
                  className={styles.middle}
                  points={middle.map((sum, i) => `${x(now + i)},${y(sum)}`).join(' ')}
                />
              </>
            )}
            {budget > 0 && (
              <line className={styles.budget} x1="0" x2="100" y1={y(budget)} y2={y(budget)} />
            )}
            <polyline points={past.map((sum, i) => `${x(i)},${y(sum)}`).join(' ')} />
            {pointed !== null && (
              <line className={styles.pointer} x1={x(pointed)} x2={x(pointed)} y1="0" y2="100" />
            )}
          </svg>
          <i style={{ left: `${x(now)}%`, bottom: `${100 - y(soFar)}%` }} />
        </div>
        <p>
          <span>{nameOf(dates[0] ?? '')}</span>
          <span>{pointed === null ? 'Point at a day to see its sum' : describe(pointed)}</span>
          <span>{nameOf(dates.at(-1) ?? '')}</span>
        </p>
      </div>
      <details>
        <summary>Show as a table</summary>
        <div className={styles.table} role="region" aria-label="Cost by day" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th scope="col">Day</th>
                <th scope="col">On this day</th>
                <th scope="col">Month until then</th>
              </tr>
            </thead>
            <tbody>
              {days.map(({ day, usd: cost }, index) => (
                <tr key={day}>
                  <th scope="row">{nameOf(day)}</th>
                  <td data-label="On this day">{usd(cost)}</td>
                  <td data-label="Month until then">{usd(past[index] ?? 0)}</td>
                </tr>
              ))}
              {future.map(({ day, sum }) => (
                <tr key={day}>
                  <th scope="row">{nameOf(day)}</th>
                  <td data-label="On this day">not known</td>
                  <td data-label="Month until then">{showRange(sum)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
