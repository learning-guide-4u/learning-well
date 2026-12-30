import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { Button } from '@/components/atoms/Button/Button';
import { useGetApprovalsQuery } from '@/api/safetyApi';
import searchImage from '@/assets/illustrations/ill-empty-search.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { SafeMarkdown } from '@/components/molecules/SafeMarkdown/SafeMarkdown';
import type { OperationStatus } from '@/types/safety';
import type { Action } from '@/types/work';
import { classNames } from '@/utils/classNames';
import { STATUS } from '@/utils/safety';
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
  /** Who took the message. */
  header?: ReactNode;
  /** Who wrote it and what it cost. */
  footer?: ReactNode;
}

/** A reply. Whatever happened to it, it says so. Only a finished one looks finished. */
export function Reply({ reply, isLast, onContinue, header, footer }: ReplyProps) {
  const { text, end, connection, isLive, actions, note, problem } = reply;
  const [busy, setBusy] = useState<'retry' | 'continue' | null>(null);
  const isLost = connection === 'lost' && !end;
  const isWriting = !end && !isLost;
  const isEmpty = !text && !actions.length; // No model could even begin.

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
      {isEmpty ? 'Send again' : 'Retry'}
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
        {header}
        {/* A reply that the user has watched stays open. */}
        {(text || isWriting) && (
          <LongText
            text={text}
            canFold={!isLive}
            isWriting={isWriting}
            isMarkdown
            showSource={(number) => {
              const source = actions.find(({ done }) => done === `Source ${number}`);
              return (
                source && (
                  <Link to={openSource(source)} aria-label={`Open ${source.done}`}>
                    [{number}]
                  </Link>
                )
              );
            }}
          />
        )}
        {actions.length > 0 && (
          <ul className={styles.actions} aria-label="Changes and sources">
            {actions.map((action, index) => (
              <ActionCard key={index} action={action} />
            ))}
          </ul>
        )}
        {isLive && <Spoken text={text} end={end} />}
        {note && isWriting && (
          <p className={styles.meta} role="status">
            <Icon name="loader" size={14} spin /> {note}
          </p>
        )}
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
            {isEmpty && problem && <img src={errorImage} alt="" width={96} height={72} />}
            <p>
              <Icon name={isLost ? 'wifi-off' : 'circle-alert'} />
              {isLost
                ? 'Connection lost. This reply is incomplete.'
                : problem || 'This reply was cut off. It is incomplete.'}
              {isEmpty && problem && ' Your message is kept.'}
            </p>
            {isLast && (
              <>
                {retry}
                {!isEmpty && goOnButton}
              </>
            )}
          </div>
        )}
        {footer}
      </div>
    </article>
  );
}

const openSource = ({ record_id: id }: Action) => `/ask?passage=${id}`;

const PLACES: Record<string, { icon: string; link: (action: Action) => string }> = {
  event: {
    icon: 'calendar',
    link: ({ record_id: id, day }) =>
      `/calendar?${day ? `day=${day}&event=${id}&at=${day}` : `event=${id}`}`,
  },
  task: { icon: 'list-checks', link: ({ record_id: id }) => `/tasks?task=${id}` },
  note: { icon: 'sticky-note', link: ({ record_id: id }) => `/notes?note=${id}` },
  passage: { icon: 'file-text', link: openSource },
};
const GONE = ['Deleted', 'Cancelled', 'Forgot'];

/** What an assistant changed, or where it found something. The user can go there and look. */
function ActionCard({ action }: { action: Action }) {
  if (action.record_kind === 'approval') return <AskedCard action={action} />;
  if (action.record_kind === 'nobody') return <NobodyCard />;
  if (action.record_kind === 'blocked') return <GuardCard action={action} isBlocked />;
  return <DoneCard action={action} />;
}

/** No assistant can do it. The user can make one that can. */
const NobodyCard = () => (
  <li className={styles.nobody}>
    <img src={searchImage} alt="" width={96} height={72} />
    <p>
      <strong>No assistant fits this request.</strong> You can give Lumi what it needs:
    </p>
    <div>
      <Link to="/assistants?new=assistant">Create an assistant</Link>
      <Link to="/assistants?new=server">Add a tool</Link>
    </div>
  </li>
);

/** The answer of the user can come later, so the card asks what became of the question. */
function AskedCard({ action }: { action: Action }) {
  const { data } = useGetApprovalsQuery({ id: [action.record_id ?? ''] });
  return <GuardCard action={action} status={data?.[0]?.status} />;
}

interface GuardCardProps {
  action: Action;
  status?: OperationStatus;
  isBlocked?: boolean;
}

/** What an assistant wanted, and why it did not simply happen. */
function GuardCard({ action: { done, title, detail }, status, isBlocked }: GuardCardProps) {
  const isOpen = status === 'waiting' || status === 'would';
  const [tone, label]: [Tone, string] = isBlocked
    ? ['error', done]
    : status
      ? STATUS[status]
      : ['neutral', done];
  return (
    <li className={styles.action}>
      <span className={styles.tile}>
        <Icon name={isBlocked ? 'shield-alert' : 'hand'} />
      </span>
      <p>
        <strong>{title}</strong>
        <span>
          {detail}
          {detail && (isOpen || isBlocked) && ' · '}
          {isOpen && (
            <Link to="/approvals">{status === 'would' ? 'Run it for real' : 'Decide'}</Link>
          )}
          {isBlocked && <Link to="/audit?decision=blocked">See the audit log</Link>}
        </span>
      </p>
      <Pill tone={tone} dot>
        {label}
      </Pill>
    </li>
  );
}

function DoneCard({ action }: { action: Action }) {
  const { done, title, detail, record_id: id, record_kind: kind } = action;
  const place = PLACES[kind];
  const canOpen = id && place && !GONE.includes(done) && (kind !== 'event' || action.day);
  const isSource = kind === 'passage';
  return (
    <li className={styles.action}>
      <span className={styles.tile}>
        <Icon name={place?.icon ?? 'brain'} />
      </span>
      <p>
        <strong>
          {done} “{title}”
        </strong>
        <span>
          {detail}
          {detail && canOpen && ' · '}
          {canOpen && (
            <Link to={place.link(action)}>{isSource ? 'Open the source' : `View ${kind}`}</Link>
          )}
        </span>
      </p>
      {!isSource && (
        <Pill tone="success" dot>
          Done
        </Pill>
      )}
    </li>
  );
}

interface LongTextProps {
  text: string;
  canFold: boolean;
  isWriting?: boolean;
  isMarkdown?: boolean;
  showSource?: (number: number) => ReactNode;
}

function LongText(props: LongTextProps) {
  const { text, canFold, isWriting = false, isMarkdown = false, showSource } = props;
  const [isOpen, setIsOpen] = useState(false);
  const isFolded = canFold && !isOpen && text.length > FOLD_AFTER;
  const shown = isFolded ? `${cut(text, FOLD_AFTER)}…` : text;
  return (
    <>
      {isMarkdown ? (
        <SafeMarkdown text={shown} isWriting={isWriting} showSource={showSource} />
      ) : (
        <p className={styles.text}>{shown}</p>
      )}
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
