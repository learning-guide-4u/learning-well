import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { classNames } from '@/utils/classNames';
import styles from './WindowedList.module.scss';

/** Rows above and below the visible part, so that quick scrolling shows no gaps. */
const EXTRA_ROWS = 5;
const GUESSED_HEIGHT = 600;

interface WindowedListProps {
  label: string;
  count: number;
  /** Every row has the same height, in pixels. This tells where each row is without drawing it. */
  rowHeight: number;
  renderRow: (index: number) => ReactNode;
  isActive: (index: number) => boolean;
  onOpen: (index: number) => void;
  /** Reports which rows are drawn, so that only their data is loaded. */
  onRange?: (first: number, last: number) => void;
}

/**
 * A long list that draws only the rows in view. Tab reaches one row, and the arrow keys, Page Up,
 * Page Down, Home and End move between them.
 */
export function WindowedList(props: WindowedListProps) {
  const { label, count, rowHeight, renderRow, isActive, onOpen, onRange } = props;
  const box = useRef<HTMLDivElement>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [height, setHeight] = useState(GUESSED_HEIGHT);
  const [focused, setFocused] = useState<number | null>(null);
  const mustFocus = useRef(false);

  const first = Math.max(0, Math.floor(scrollTop / rowHeight) - EXTRA_ROWS);
  const last = Math.min(count - 1, Math.ceil((scrollTop + height) / rowHeight) + EXTRA_ROWS);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => setHeight(element.clientHeight || GUESSED_HEIGHT));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => onRange?.(first, last), [first, last, onRange]);

  useLayoutEffect(() => {
    if (!mustFocus.current || focused === null) return;
    mustFocus.current = false;
    box.current
      ?.querySelector<HTMLElement>(`[data-index="${focused}"]`)
      ?.focus({ preventScroll: true });
  }, [focused]);

  function moveFocus(event: KeyboardEvent) {
    const page = Math.max(1, Math.floor(height / rowHeight) - 1);
    const from = focused ?? tabStop;
    const targets: Record<string, number> = {
      ArrowDown: from + 1,
      ArrowUp: from - 1,
      PageDown: from + page,
      PageUp: from - page,
      Home: 0,
      End: count - 1,
    };
    const wanted = targets[event.key];
    const element = box.current;
    if (wanted === undefined || !element) return;
    event.preventDefault();
    const next = Math.min(Math.max(0, wanted), count - 1);
    const top = next * rowHeight;
    if (top < element.scrollTop) element.scrollTop = top;
    else if (top + rowHeight > element.scrollTop + height) {
      element.scrollTop = top + rowHeight - height;
    }
    setScrollTop(element.scrollTop);
    mustFocus.current = next !== focused;
    setFocused(next);
  }

  const rows = Array.from({ length: Math.max(0, last - first + 1) }, (_, n) => first + n);
  // The row with the focus stays, even out of view. Otherwise the keyboard would lose its place.
  if (focused !== null && focused < count && !rows.includes(focused)) rows.push(focused);
  const active = rows.find(isActive);
  const tabStop =
    focused !== null && focused < count ? focused : (active ?? Math.ceil(scrollTop / rowHeight));

  return (
    <div
      ref={box}
      className={styles.box}
      onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}
      onKeyDown={moveFocus}
    >
      <ul aria-label={label} style={{ height: count * rowHeight }}>
        {rows.map((index) => (
          <li
            key={index}
            aria-setsize={count}
            aria-posinset={index + 1}
            style={{ height: rowHeight, transform: `translateY(${index * rowHeight}px)` }}
          >
            <button
              type="button"
              data-index={index}
              tabIndex={index === tabStop ? 0 : -1}
              aria-current={isActive(index) || undefined}
              className={classNames(styles.row, isActive(index) && styles.active)}
              onFocus={() => setFocused(index)}
              onClick={() => onOpen(index)}
            >
              {renderRow(index)}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
