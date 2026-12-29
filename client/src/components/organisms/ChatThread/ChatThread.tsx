import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import type { ReplyView } from '@/hooks/useReply';
import styles from './ChatThread.module.scss';

/** Longer messages are folded, so that one of them does not fill the whole page. */
const FOLD_AFTER = 1_500;
const SPEAK_EVERY_MS = 2_000;
const NEAR_END_PX = 80;
const count = new Intl.NumberFormat();

/** The scrolling part. While the user is at the end, it stays at the end as the text grows. */
export function ChatThread({ label, children }: { label: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const isAtEnd = useRef(true);

  useLayoutEffect(() => {
    const [outer, inner] = [box.current, content.current];
    if (!outer || !inner) return;
    const goToEnd = () => {
      if (isAtEnd.current) outer.scrollTop = outer.scrollHeight;
    };
    goToEnd();
    if (!('ResizeObserver' in window)) return;
    const observer = new ResizeObserver(goToEnd);
    observer.observe(inner);
    observer.observe(outer); // Such as when a reminder takes some of the space.
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={box}
      className={styles.thread}
      role="region"
      aria-label={label}
      tabIndex={0}
      onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => {
        isAtEnd.current = scrollHeight - scrollTop - clientHeight < NEAR_END_PX;
      }}
    >
      <div ref={content} className={styles.messages}>
        {children}
      </div>
    </div>
  );
}

/** Text is shown as text and never run, whatever it contains. */
export const UserMessage = memo(function UserMessage({ text, note }: UserMessageProps) {
  return (
    <article className={styles.user} aria-label="You">
      <LongText text={text} canFold />
      {note && <p className={styles.meta}>{note}</p>}
    </article>
  );
});

interface UserMessageProps {
  text: string;
  /** Such as that it is not sent yet. */
  note?: string;
}

interface ReplyProps {
  reply: ReplyView & { isLive: boolean };
  /** Only the last reply can go on. */
  isLast: boolean;
  onContinue: (fromStart: boolean) => Promise<void>;
}

/** A reply. Whatever happened to it, it says so. Only a finished one looks finished. */
export function Reply({ reply, isLast, onContinue }: ReplyProps) {
  const { text, end, connection, isLive } = reply;
  const [busy, setBusy] = useState<'retry' | 'continue' | null>(null);
  const isLost = connection === 'lost' && !end;
  const isWriting = !end && !isLost;

  async function goOn(fromStart: boolean) {
    setBusy(fromStart ? 'retry' : 'continue');
    await onContinue(fromStart);
    setBusy(null);
  }

  const retry = (
    <Button
      variant="secondary"
      icon="refresh-cw"
      loading={busy === 'retry'}
      onClick={() => void goOn(true)}
    >
      Retry
    </Button>
  );
  const goOnButton = (
    <Button
      variant="secondary"
      icon="play"
      loading={busy === 'continue'}
      onClick={() => void goOn(false)}
    >
      {end === 'stopped' ? 'Continue' : 'Continue from here'}
    </Button>
  );

  return (
    <article className={styles.reply} aria-label="Lumi" aria-busy={isWriting}>
      <span className={styles.avatar}>
        <Icon name="sparkles" />
      </span>
      <div className={classNames(styles.card, (isLost || end === 'incomplete') && styles.broken)}>
        {/* A reply that the user has watched stays open. */}
        <LongText text={text} canFold={!isLive} isWriting={isWriting} />
        {isLive && <Spoken text={text} end={end} />}
        {connection === 'reconnecting' && !end && (
          <p className={styles.meta}>
            <Icon name="loader" size={14} spin /> The connection broke off. Reconnecting…
          </p>
        )}
        {connection === 'resumed' && (
          <p className={styles.meta}>
            <Icon name="refresh-cw" size={14} /> Resumed after reconnecting · no text was repeated
          </p>
        )}
        {end === 'stopped' && (
          <div className={styles.state}>
            <p>Stopped by you</p>
            {isLast && goOnButton}
          </div>
        )}
        {(isLost || end === 'incomplete') && (
          <div className={styles.state} role={isLive ? 'alert' : undefined}>
            <p>
              <Icon name={isLost ? 'wifi-off' : 'circle-alert'} />
              {isLost
                ? 'Connection lost. This reply is incomplete.'
                : 'This reply was cut off. It is incomplete.'}
            </p>
            {isLast && (
              <>
                {retry}
                {goOnButton}
              </>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

interface LongTextProps {
  text: string;
  canFold: boolean;
  isWriting?: boolean;
}

function LongText({ text, canFold, isWriting = false }: LongTextProps) {
  const [isOpen, setIsOpen] = useState(false);
  const isFolded = canFold && !isOpen && text.length > FOLD_AFTER;
  return (
    <>
      <p className={styles.text}>
        {isFolded ? `${cut(text, FOLD_AFTER)}…` : text}
        {isWriting && <span className={styles.cursor} aria-hidden="true" />}
      </p>
      {canFold && text.length > FOLD_AFTER && (
        <button
          type="button"
          className={styles.more}
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen ? 'Show less' : `Show more (${count.format(text.length)} characters)`}
        </button>
      )}
    </>
  );
}

/** Cuts a text, but never in the middle of an emoji. */
function cut(text: string, length: number): string {
  const isHalf = /[\uD800-\uDBFF]/.test(text.charAt(length - 1));
  return text.slice(0, isHalf ? length - 1 : length);
}

/** Reads the reply aloud in portions. A screen reader would stumble over every small piece. */
function Spoken({ text, end }: Pick<ReplyView, 'text' | 'end'>) {
  const [spoken, setSpoken] = useState({ from: 0, to: 0 });
  const latest = useRef(text);
  useEffect(() => {
    latest.current = text;
  }, [text]);
  useEffect(() => {
    const next = () =>
      setSpoken(({ to }) => {
        const all = latest.current;
        const space = end ? all.length : all.lastIndexOf(' ') + 1; // Only whole words.
        return space > to ? { from: to, to: space } : { from: to, to };
      });
    if (end) {
      const last = setTimeout(next);
      return () => clearTimeout(last);
    }
    const timer = setInterval(next, SPEAK_EVERY_MS);
    return () => clearInterval(timer);
  }, [end]);
  return (
    <p className="visually-hidden" aria-live="polite">
      {text.slice(spoken.from, spoken.to)}
      {end === 'complete' && ' Reply finished.'}
    </p>
  );
}
