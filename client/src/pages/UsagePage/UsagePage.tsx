import { Fragment, useState } from 'react';
import { Link } from 'react-router';
import { useGetSpentQuery, useGetUsageQuery } from '@/api/modelsApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { CallList } from '@/components/organisms/CallList/CallList';
import { useNameOf } from '@/components/organisms/ChatThread/RoutePanel';
import { useNow } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import type { ModelCall, Spent, Usage, UsageGroup } from '@/types/models';
import { localZone, showDay } from '@/utils/dates';
import { exactUsd, modelName, showCount, showUsd } from '@/utils/money';
import { toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { CallTextDialog } from './CallTextDialog';
import styles from './UsagePage.module.scss';

const fresh = { refetchOnMountOrArgChange: true };
const ASSISTANTS: Record<string, string> = {
  general: 'General assistant',
  personal: 'Personal assistant',
  calendar: 'Calendar assistant',
  tasks: 'Task assistant',
  documents: 'Documents assistant',
  research: 'Research assistant',
  tables: 'Tables assistant',
  meeting: 'Meeting notes',
  slides: 'Presentations',
  email: 'Email drafts',
  router: 'Choosing the assistant',
  workflow: 'Workflows',
  '': 'Checks and comparisons',
};
/** What a call was for that belongs to no chat. */
const PURPOSES: Record<string, string> = {
  compare: 'Comparison',
  documents: 'Question to your documents',
  meeting: 'Meeting notes',
  slides: 'Presentation',
  email: 'Email draft',
  learn: 'Learning about you',
  route: 'Choosing the assistant',
  workflow: 'Workflow',
  test: 'Quality test',
  judge: 'Judge of a quality test',
};
const messages = (number: number) => `${showCount(number)} message${number === 1 ? '' : 's'}`;

/** What the language models have cost, for what, and where it went wrong. */
export default function UsagePage() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const usage = useGetUsageQuery(localZone(), fresh);
  const spent = useGetSpentQuery({ offset: (page - 1) * size, limit: size }, fresh);
  const showSkeleton = useSkeleton(usage.isLoading || spent.isLoading);
  const [openCall, setOpenCall] = useState<ModelCall | null>(null);
  const error = usage.error ?? spent.error;

  if (showSkeleton) return <ListSkeleton label="Loading the costs…" />;
  if (!usage.data || !spent.data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load the costs"
        action={
          <Button
            variant="secondary"
            icon="refresh-cw"
            onClick={() => {
              void usage.refetch();
              void spent.refetch();
            }}
          >
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  const { today, week, month, all, monthly_budget_usd: budget } = usage.data;
  const tiles = [
    ['Today', today.usd, messages(today.replies)],
    ['This week', week.usd, messages(week.replies)],
    ['This month', month.usd, budget ? `of $${budget} budget` : messages(month.replies)],
    ['All time', all.usd, messages(all.replies)],
  ] as const;
  const isOver = budget > 0 && Number(month.usd) > budget;

  return (
    <div className={styles.page}>
      <p className={styles.lead}>
        Every amount is counted from the tokens that the provider reports, and from its price at
        that time.
      </p>
      {error && (
        <ListNotice icon="wifi-off">These numbers may be out of date. Lumi tries again.</ListNotice>
      )}
      {isOver && (
        <ListNotice icon="triangle-alert">
          You have passed your budget for this month. Lumi goes on. A cheaper default model on the{' '}
          <Link to="/models">Models</Link> screen helps most.
        </ListNotice>
      )}
      <dl className={styles.tiles}>
        {tiles.map(([name, usd, detail]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <strong>{showUsd(usd)}</strong>
              <span>{detail}</span>
              <small>exactly {exactUsd(usd)}</small>
            </dd>
          </div>
        ))}
        <div>
          <dt>Failed tries this month</dt>
          <dd>
            <strong>{showCount(month.failed_calls)}</strong>
            <span>of {showCount(month.calls)} tries</span>
            <small>cost {exactUsd(month.failed_usd)}</small>
          </dd>
        </div>
      </dl>
      <div className={styles.columns}>
        <DayChart days={usage.data.days} />
        <Groups usage={usage.data} />
      </div>
      <h2>Messages</h2>
      {spent.data.items.length === 0 ? (
        <ListState image={emptyList} title="Nothing was spent yet">
          Ask something in the <Link to="/chat">chat</Link>, and each answer appears here with its
          cost.
        </ListState>
      ) : (
        <>
          <SpentTable items={spent.data.items} onOpen={setOpenCall} />
          <Pagination
            total={spent.data.total}
            page={page}
            size={size}
            onPage={setPage}
            onSize={(value) => {
              setSize(value);
              setPage(1);
            }}
          />
        </>
      )}
      {openCall && <CallTextDialog call={openCall} onClose={() => setOpenCall(null)} />}
    </div>
  );
}

/** One bar for each of the last seven days. The same is said in words above it. */
function DayChart({ days }: { days: Usage['days'] }) {
  const highest = days.reduce((a, b) => (Number(b.usd) > Number(a.usd) ? b : a));
  const top = Number(highest.usd);
  const nameOf = (day: string, style: 'short' | 'long') => showDay(day, { weekday: style });
  return (
    <figure className={styles.chart}>
      <figcaption>
        <h2>Cost per day (USD)</h2>
        <p>
          {top > 0
            ? `The highest of the last 7 days was ${nameOf(highest.day, 'long')} with ${showUsd(highest.usd)}.`
            : 'Nothing was spent in the last 7 days.'}
        </p>
      </figcaption>
      <ol>
        {days.map(({ day, usd, replies }, index) => (
          <li key={day} title={`${nameOf(day, 'long')}: ${exactUsd(usd)}, ${messages(replies)}`}>
            <span>{Number(usd) > 0 ? showUsd(usd) : '–'}</span>
            <span
              className={styles.bar}
              aria-hidden="true"
              style={{ height: `${top > 0 ? (100 * Number(usd)) / top : 0}px` }}
            />
            <span>{index === days.length - 1 ? 'Today' : nameOf(day, 'short')}</span>
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** Where the money of this month went. */
function Groups({ usage }: { usage: Usage }) {
  const nameOf = useNameOf();
  const rows = (groups: UsageGroup[], isModel: boolean) =>
    groups.map(({ name, instructions, usd, calls, input_tokens: read, output_tokens: written }) => (
      <tr key={`${name} ${instructions}`}>
        <th scope="row">
          {isModel ? modelName(name) : (ASSISTANTS[name] ?? nameOf(name))}
          {instructions && <small>wording {instructions}</small>}
        </th>
        <td data-label="Tries">{showCount(calls)}</td>
        <td data-label="Read">{showCount(read)}</td>
        <td data-label="Written">{showCount(written)}</td>
        <td data-label="Cost">{exactUsd(usd)}</td>
      </tr>
    ));
  return (
    <section className={styles.chart}>
      <h2>Where it went this month</h2>
      <p>
        A short question can still cost much, because the model also reads the instructions, the
        earlier messages and what its tools found. “Read” counts all of that in tokens.
      </p>
      <div
        className={styles.table}
        role="region"
        aria-label="Costs by model and assistant"
        tabIndex={0}
      >
        <table>
          <thead>
            <tr>
              <th scope="col">Model or assistant</th>
              <th scope="col">Tries</th>
              <th scope="col">Read</th>
              <th scope="col">Written</th>
              <th scope="col">Cost</th>
            </tr>
          </thead>
          <tbody>{rows(usage.by_model, true)}</tbody>
          <tbody>{rows(usage.by_assistant, false)}</tbody>
        </table>
      </div>
    </section>
  );
}

interface SpentTableProps {
  items: Spent[];
  onOpen: (call: ModelCall) => void;
}

function SpentTable({ items, onOpen }: SpentTableProps) {
  const [openId, setOpenId] = useState('');
  const now = useNow();
  return (
    <div className={styles.table} role="region" aria-label="Messages with their costs" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">Chat</th>
            <th scope="col">When</th>
            <th scope="col">Model used</th>
            <th scope="col">Cost</th>
            <th scope="col">
              <span className="visually-hidden">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const { calls, usd, title, chat_id: chatId, is_fallback: isFallback } = item;
            const id = calls[0]?.id ?? '';
            const last = calls.at(-1);
            const hasFailed = last && last.result !== 'ok' && last.result !== 'stopped';
            const isOpen = openId === id;
            const tries = `${calls.length} ${calls.length === 1 ? 'try' : 'tries'}`;
            const name = title || (chatId ? 'Chat' : (PURPOSES[last?.purpose ?? ''] ?? 'Check'));
            return (
              <Fragment key={id}>
                <tr>
                  <th scope="row">
                    {chatId && title ? <Link to={`/chat?id=${chatId}`}>{name}</Link> : name}
                  </th>
                  <td>{whenOf(item.started_at, now)}</td>
                  <td>
                    {modelName(item.model)} {isFallback && <Pill tone="warning">fallback</Pill>}
                    {hasFailed && <Pill tone="error">failed</Pill>}
                  </td>
                  <td data-label="Cost">{exactUsd(usd)}</td>
                  <td>
                    <Button
                      variant="ghost"
                      aria-expanded={isOpen}
                      aria-label={`${tries} for ${name}, ${whenOf(item.started_at, now)}`}
                      onClick={() => setOpenId(isOpen ? '' : id)}
                    >
                      {tries}
                    </Button>
                  </td>
                </tr>
                {isOpen && (
                  <tr className={styles.open}>
                    <td colSpan={5}>
                      <CallList calls={calls} usd={usd} onOpen={onOpen} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
