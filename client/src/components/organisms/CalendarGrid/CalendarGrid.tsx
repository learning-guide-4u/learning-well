import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import type { CalendarItem, Due } from '@/types/api';
import {
  clockChange,
  isElsewhere,
  moveByKey,
  moveTimes,
  ownTime,
  placeOf,
  planDays,
  type CalendarView,
  type DayPlan,
  type Piece,
} from '@/utils/calendar';
import { classNames } from '@/utils/classNames';
import { showDay, wallClock } from '@/utils/dates';
import { formatTime } from '@/utils/formatTime';
import styles from './CalendarGrid.module.scss';

/** The height of an hour in pixels. Half an hour is then large enough to click. */
const HOUR = 64;
/** The width in pixels that an event needs to be clicked. */
const NARROWEST = 38;
/** From this length in minutes, the time has its own line. */
const TWO_LINES = 35;
/** The lines of a day in a month. All weeks are equally high, so nothing jumps while loading. */
const MOST_IN_MONTH = 3;

export type EventColour = 'teal' | 'violet' | 'blue' | 'green' | 'amber';

interface CalendarGridProps {
  label: string;
  view: CalendarView;
  days: string[];
  /** The day that the keyboard is on. */
  day: string;
  now: number;
  zone: string;
  firstWeekday: number;
  items: CalendarItem[];
  isLoading: boolean;
  canMove: boolean;
  openItem: CalendarItem | undefined;
  isRepeating: (item: CalendarItem) => boolean;
  colourOf: (item: CalendarItem) => EventColour;
  onDay: (day: string) => void;
  onOpenDay: (day: string) => void;
  onOpen: (item: CalendarItem) => void;
  /** Returns whether the event was moved. */
  onMove: (item: CalendarItem, times: Times) => Promise<boolean>;
}

interface Times {
  start: Due;
  end: Due;
}

/** The mouse must move this far, or it was only a click. */
const DRAG_FROM = 6;
/** A dragged event stops at every quarter of an hour. */
const STEP = 15;

const NOTHING: DayPlan = { strip: [], hours: [] };

/**
 * Days side by side, or a month in weeks. The arrow keys move from day to day. Only the events of the
 * chosen day are reached with Tab, so that a full month does not need a hundred presses.
 */
export function CalendarGrid(props: CalendarGridProps) {
  const { label, view, days, day, now, zone, firstWeekday, items, isLoading } = props;
  const grid = useRef<HTMLDivElement>(null);
  const hasMoved = useRef(false);
  // While the user drags an event, it is drawn at the new place. New data ends that by itself.
  const [drag, setDrag] = useState<{ items: CalendarItem[]; item: CalendarItem; times: Times }>();
  const hasDragged = useRef(false);
  const isDragging = drag?.items === items;
  const shown = isDragging
    ? items.map((item) => (item === drag.item ? { ...item, ...drag.times } : item))
    : items;
  const plans = planDays(shown, days, zone);
  const today = wallClock(now, zone).slice(0, 10);

  // The new day may be on another page, so its button exists only after drawing.
  useEffect(() => {
    if (!hasMoved.current) return;
    hasMoved.current = false;
    grid.current?.querySelector<HTMLElement>(`[data-day="${day}"]`)?.focus();
  }, [day]);

  // Start at eight, or earlier if something does.
  const starts = [...plans.values()].flatMap(({ hours }) =>
    hours.filter(({ startsBefore }) => !startsBefore).map(({ from }) => from / 60),
  );
  const firstHour = Math.min(8, ...starts);
  const firstDay = days[0];
  useLayoutEffect(() => {
    if (view !== 'month') grid.current?.scrollTo?.({ top: (firstHour - 0.25) * HOUR });
    // Not after each change of an event, because the page must not jump while the user reads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, firstDay, isLoading]);

  function onKeyDown(event: KeyboardEvent) {
    if (event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
    const next = moveByKey(event.key, day, firstWeekday);
    if (!next) return;
    event.preventDefault(); // The page must not scroll as well.
    hasMoved.current = true;
    props.onDay(next);
  }

  function startDrag(event: ReactPointerEvent, { item, from, startsBefore }: Piece, date: string) {
    hasDragged.current = false;
    // On a touch screen, the same movement scrolls the page.
    if (!props.canMove || event.button !== 0 || event.pointerType === 'touch') return;
    const { clientX, clientY } = event;
    const scrolled = () => grid.current?.scrollTop ?? 0;
    const startTop = clientY + scrolled();
    const hasHours = Boolean((event.target as Element).closest('[data-hours]'));
    const listening = new AbortController();
    const { signal } = listening;
    let target = date;
    let times: Times | null = null;

    function stop() {
      listening.abort();
      setDrag(undefined);
    }
    function onPointerMove({ clientX: x, clientY: y }: PointerEvent) {
      if (!hasDragged.current && Math.hypot(x - clientX, y - clientY) < DRAG_FROM) return;
      hasDragged.current = true;
      const below = document.elementFromPoint(x, y)?.closest<HTMLElement>('[data-date]');
      target = below?.dataset.date ?? target;
      const days = (Date.parse(target) - Date.parse(date)) / 86_400_000;
      let minutes = 0;
      if (hasHours) {
        minutes = Math.round((((y + scrolled() - startTop) / HOUR) * 60) / STEP) * STEP;
        // An event that started at 10:10 goes to 10:15, not to 10:25.
        if (!startsBefore && minutes !== 0) minutes -= from % STEP;
        if (!startsBefore) minutes = Math.min(Math.max(minutes, -from), 1440 - STEP - from);
      }
      times = days || minutes ? moveTimes(item, days, minutes, zone) : null;
      setDrag(times ? { items, item, times } : undefined);
    }
    function onPointerUp() {
      listening.abort();
      if (times) void props.onMove(item, times).then((isMoved) => isMoved || setDrag(undefined));
    }
    addEventListener('pointermove', onPointerMove, { signal });
    addEventListener('pointerup', onPointerUp, { signal });
    // The click that ends a drag comes before the timer. A later one is a real click.
    const forget = () => setTimeout(() => (hasDragged.current = false));
    addEventListener('pointerup', forget, { once: true });
    addEventListener('pointercancel', stop, { signal });
    addEventListener('keydown', ({ key }) => key === 'Escape' && stop(), { signal });
  }

  function dayButton(date: string) {
    const { strip, hours } = plans.get(date) ?? NOTHING;
    const pieces = [...strip, ...hours];
    const clashes = pieces.filter(({ item }) => item.clashes.length > 0).length;
    const change = clockChange(date, zone);
    const words = [
      showDay(date, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }),
      date === today && 'today',
      count(pieces.length, 'event'),
      clashes > 0 && `${clashes} with a clash`,
      change !== 0 && describeChange(change),
      ...pieces.slice(0, MOST_IN_MONTH).map(({ item }) => item.title),
    ];
    return (
      <button
        type="button"
        data-day={date}
        tabIndex={date === day ? 0 : -1}
        aria-current={date === today ? 'date' : undefined}
        className={styles.day}
        onClick={() => props.onOpenDay(date)}
      >
        <span aria-hidden="true">
          {view !== 'month' && showDay(date, { weekday: 'short' })} <b>{Number(date.slice(8))}</b>
        </span>
        <span className="visually-hidden">{words.filter(Boolean).join(', ')}</span>
        {change !== 0 && (
          <span aria-hidden="true" className={styles.change}>
            <Icon name="clock" size={12} /> {change > 0 ? '+' : '−'}
            {Math.abs(change)} min
          </span>
        )}
      </button>
    );
  }

  const chip = (piece: Piece, date: string, style?: CSSProperties) => (
    <EventChip
      key={`${piece.item.event_id} ${piece.item.day}`}
      piece={piece}
      zone={zone}
      style={style}
      colour={props.colourOf(piece.item)}
      isOpen={piece.item === props.openItem}
      isRepeating={props.isRepeating(piece.item)}
      isReachable={date === day}
      canMove={props.canMove}
      onPointerDown={(event) => startDrag(event, piece, date)}
      onOpen={() => {
        // The end of a drag is also a click, but not one that opens the event.
        if (!hasDragged.current) props.onOpen(piece.item);
      }}
    />
  );

  const common = {
    ref: grid,
    role: 'grid',
    'aria-label': label,
    'aria-busy': isLoading,
    onKeyDown,
  } as const;

  if (view === 'month') {
    const weeks = Array.from({ length: days.length / 7 }, (_, n) => days.slice(n * 7, n * 7 + 7));
    return (
      <div {...common} className={classNames(styles.grid, styles.month)}>
        <div role="row" className={styles.row}>
          {weeks[0]?.map((date) => (
            <div key={date} role="columnheader">
              {showDay(date, { weekday: 'short' })}
            </div>
          ))}
        </div>
        {weeks.map((week) => (
          <div key={week[0]} role="row" className={styles.row}>
            {week.map((date) => {
              const { strip, hours } = plans.get(date) ?? NOTHING;
              const pieces = [...strip, ...hours];
              // The last line tells how many are hidden, if any are.
              const most = pieces.length > MOST_IN_MONTH ? MOST_IN_MONTH - 1 : pieces.length;
              return (
                <div
                  key={date}
                  role="gridcell"
                  data-date={date}
                  aria-selected={date === day}
                  className={classNames(
                    styles.cell,
                    date === today && styles.today,
                    date.slice(0, 7) !== day.slice(0, 7) && styles.other,
                  )}
                >
                  {dayButton(date)}
                  {pieces.slice(0, most).map((piece) => chip(piece, date))}
                  {pieces.length > most && (
                    <button
                      type="button"
                      tabIndex={date === day ? 0 : -1}
                      className={styles.more}
                      onClick={() => props.onOpenDay(date)}
                    >
                      {pieces.length - most} more
                    </button>
                  )}
                  {pieces.length > 0 && (
                    <span aria-hidden="true" className={styles.count}>
                      {pieces.length}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    );
  }

  const stripRows = Math.max(...days.map((date) => plans.get(date)?.strip.length ?? 0));
  // A day with many events at the same time gets a wider column, and the grid scrolls sideways.
  const columns = days.map((date) => {
    const lanes = (plans.get(date)?.hours ?? []).map((piece) => piece.lanes);
    return `minmax(${Math.max(96, ...lanes.map((most) => most * NARROWEST))}px, 1fr)`;
  });
  const nowClock = wallClock(now, zone);
  const nowTop = (Number(nowClock.slice(11, 13)) + Number(nowClock.slice(14, 16)) / 60) * HOUR;
  return (
    <div
      {...common}
      className={classNames(styles.grid, styles.hours)}
      style={
        {
          '--columns': columns.join(' '),
          '--hour': `${HOUR}px`,
          '--strip-rows': stripRows,
        } as CSSProperties
      }
    >
      <div role="rowgroup" className={styles.top}>
        <div role="row" className={styles.row}>
          <div role="columnheader">
            <span className="visually-hidden">Time</span>
          </div>
          {days.map((date) => (
            <div
              key={date}
              role="columnheader"
              className={date === today ? styles.today : undefined}
            >
              {dayButton(date)}
            </div>
          ))}
        </div>
        {stripRows > 0 && (
          <div role="row" className={styles.row}>
            <div role="rowheader">All day</div>
            {days.map((date) => (
              <div key={date} role="gridcell" data-date={date} className={styles.strip}>
                {plans.get(date)?.strip.map((piece) => chip(piece, date))}
              </div>
            ))}
          </div>
        )}
      </div>
      <div role="rowgroup">
        <div role="row" className={classNames(styles.row, styles.body)}>
          <div role="rowheader">
            <span className="visually-hidden">Hours</span>
            {Array.from({ length: 23 }, (_, hour) => (
              <span key={hour} aria-hidden="true" style={{ top: (hour + 1) * HOUR }}>
                {formatTime((hour + 1) * 3_600_000, 'UTC')}
              </span>
            ))}
          </div>
          {days.map((date) => (
            <div
              key={date}
              role="gridcell"
              data-date={date}
              data-hours
              aria-selected={date === day}
              className={classNames(styles.column, date === today && styles.today)}
            >
              {date === today && <span className={styles.now} style={{ top: nowTop }} />}
              {plans.get(date)?.hours.map((piece) =>
                chip(piece, date, {
                  // Not lower than the last half hour, or it would be cut off.
                  top: (Math.min(piece.from, 1410) / 60) * HOUR,
                  height: (Math.max(piece.to - piece.from, 30) / 60) * HOUR - 2,
                  left: `${(piece.lane / piece.lanes) * 100}%`,
                  width: `calc(${100 / piece.lanes}% - 3px)`,
                }),
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

interface EventChipProps {
  piece: Piece;
  zone: string;
  style?: CSSProperties;
  colour: EventColour;
  isOpen: boolean;
  isRepeating: boolean;
  isReachable: boolean;
  canMove: boolean;
  onPointerDown: (event: ReactPointerEvent) => void;
  onOpen: () => void;
}

/** One event on one day. Signs with words for screen readers say what the colours show. */
function EventChip(props: EventChipProps) {
  const { piece, zone, style, colour, isOpen, isRepeating, isReachable, canMove, onOpen } = props;
  const { item, startsBefore, endsAfter } = piece;
  const { start, end } = item;
  let time = '';
  if (typeof start !== 'string' && typeof end !== 'string') {
    time = startsBefore
      ? `until ${endsAfter ? 'later' : formatTime(Date.parse(end.at), zone)}`
      : formatTime(Date.parse(start.at), zone);
    if (isElsewhere(start, zone)) {
      if (!startsBefore) time += ` · ${ownTime(start, zone)} ${placeOf(start.zone)}`;
    } else if (isElsewhere(end, zone)) {
      time += ` · ends ${ownTime(end, zone)} ${placeOf(end.zone)}`;
    }
  }
  const hasClash = item.clashes.length > 0;
  return (
    <button
      type="button"
      tabIndex={isReachable ? 0 : -1}
      aria-expanded={isOpen}
      title={`${item.title}${time && `, ${time}`}`}
      className={classNames(
        styles.chip,
        styles[colour],
        hasClash && styles.clash,
        canMove && styles.movable,
        piece.to - piece.from < TWO_LINES && styles.short,
      )}
      style={style}
      onPointerDown={props.onPointerDown}
      onClick={onOpen}
    >
      <span className={styles.text}>
        <span className={styles.name}>
          {startsBefore && <Sign icon="chevron-left" words="Continued: " />}
          {hasClash && <Sign icon="triangle-alert" words="Clashes: " />}
          <strong>{item.title}</strong>
          {isRepeating && <Sign icon="repeat" words=", repeats" />}
          {item.exception && (
            <span className={styles.dot}>
              <span className="visually-hidden">, {item.exception}</span>
            </span>
          )}
          {endsAfter && <Sign icon="chevron-right" words=", continues next day" />}
        </span>
        {time && (
          <span className={styles.time}>
            <span className="visually-hidden">, </span>
            {time}
          </span>
        )}
      </span>
    </button>
  );
}

function Sign({ icon, words }: { icon: string; words: string }) {
  return (
    <>
      <Icon name={icon} size={12} />
      <span className="visually-hidden">{words}</span>
    </>
  );
}

const count = (number: number, word: string) =>
  `${number || 'no'} ${word}${number === 1 ? '' : 's'}`;

const describeChange = (minutes: number) =>
  `the clocks go ${minutes > 0 ? 'forward' : 'back'} ${Math.abs(minutes)} minutes`;
