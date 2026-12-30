import { useCallback, useState } from 'react';
import { useSearchParams } from 'react-router';
import {
  saveFile,
  useGetLogInfiniteQuery,
  useGetSafetyQuery,
  useLazyGetLogLineQuery,
  useVerifyLogMutation,
} from '@/api/safetyApi';
import emptyInbox from '@/assets/illustrations/ill-empty-inbox.svg';
import emptySearch from '@/assets/illustrations/ill-empty-search.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import { SearchBox } from '@/components/molecules/SearchBox/SearchBox';
import { WindowedList } from '@/components/molecules/WindowedList/WindowedList';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useMedia, useSettled } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import type { LogCheck, LogLine } from '@/types/safety';
import { addDays, toInstant, today, localZone, wallClock } from '@/utils/dates';
import { DECISIONS } from '@/utils/safety';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './AuditPage.module.scss';

const DAYS: Record<string, [string, number | null]> = {
  all: ['Any day', null],
  today: ['Today', 0],
  week: ['Last 7 days', 6],
  month: ['Last 30 days', 29],
};
const OTHERS = { you: 'You', lumi: 'Lumi itself', files: 'File access' };
const count = new Intl.NumberFormat();

const sinceOf = (days: string): string => {
  const back = DAYS[days]?.[1] ?? null;
  return back === null ? '' : (toInstant(addDays(today(), -back), '00:00', localZone()) ?? '');
};

/** What the assistants did, which rule decided it, and the proof that nobody changed the list. */
export default function AuditPage() {
  const [address] = useSearchParams(); // Another screen can open it with a choice made.
  const [words, setWords] = useState('');
  const [who, setWho] = useState(address.get('who') ?? '');
  const [decision, setDecision] = useState(address.get('decision') ?? '');
  const [days, setDays] = useState('all');
  const [open, setOpen] = useState<LogLine | null>(null);
  const q = useSettled(words).trim();
  const filter = { q, who, decision, since: sinceOf(days) };
  const { data, error, isLoading, hasNextPage, isFetchingNextPage, fetchNextPage, refetch } =
    useGetLogInfiniteQuery(filter);
  const { data: safety } = useGetSafetyQuery();
  const showSkeleton = useSkeleton(isLoading);
  const isWide = useMedia('(min-width: 900px)');

  const names: Record<string, string> = { ...safety?.names, ...OTHERS };
  const lines = data?.pages.flatMap(({ items }) => items) ?? [];
  const total = data?.pages[0]?.total ?? 0;
  const loaded = lines.length;
  const onRange = useCallback(
    (_: number, last: number) => {
      if (last >= loaded - 20 && hasNextPage && !isFetchingNextPage) void fetchNextPage();
    },
    [loaded, hasNextPage, isFetchingNextPage, fetchNextPage],
  );

  return (
    <div className={styles.page}>
      <Proof onOpen={setOpen} />
      <div className={styles.filters}>
        <SearchBox label="Search the log" value={words} onChange={setWords} />
        <Select
          aria-label="Who"
          options={[
            { value: '', label: 'Who: all' },
            ...Object.entries(names).map(([value, label]) => ({ value, label })),
          ]}
          value={who}
          onChange={(event) => setWho(event.target.value)}
        />
        <Select
          aria-label="Decision"
          options={[
            { value: '', label: 'Decision: all' },
            ...Object.entries(DECISIONS).map(([value, [, label]]) => ({ value, label })),
          ]}
          value={decision}
          onChange={(event) => setDecision(event.target.value)}
        />
        <Select
          aria-label="Time"
          options={Object.entries(DAYS).map(([value, [label]]) => ({ value, label }))}
          value={days}
          onChange={(event) => setDays(event.target.value)}
        />
      </div>
      {showSkeleton && <ListSkeleton label="Loading the log…" />}
      {!showSkeleton && !data && error && (
        <NotLoaded title="Could not load the log" error={error} onRetry={refetch} />
      )}
      {!showSkeleton && data && error && (
        <ListNotice icon="refresh-cw" onRefresh={() => void refetch()}>
          The list could not be updated.
        </ListNotice>
      )}
      {!showSkeleton && data && total === 0 && (
        <ListState
          image={q || who || decision || days !== 'all' ? emptySearch : emptyInbox}
          title={q || who || decision || days !== 'all' ? 'Nothing fits' : 'The log is empty'}
        >
          {q || who || decision || days !== 'all'
            ? 'Try fewer words, or choose “all”.'
            : 'As soon as an assistant does something, it is written down here.'}
        </ListState>
      )}
      {!showSkeleton && total > 0 && (
        <>
          <div className={styles.names} aria-hidden="true">
            <span>Time</span>
            <span>Who</span>
            <span>What</span>
            <span>Decision</span>
            <span>Rule</span>
          </div>
          <WindowedList
            key={JSON.stringify(filter)} // Another search starts at the top.
            label="Audit log"
            count={loaded}
            rowHeight={isWide ? 44 : 78}
            onRange={onRange}
            isActive={(index) => lines[index]?.number === open?.number}
            onOpen={(index) => setOpen(lines[index] ?? null)}
            renderRow={(index) => <Row line={lines[index]} names={names} />}
          />
          <p className={styles.count} role="status">
            Showing {count.format(loaded)} of {count.format(total)}
            {hasNextPage && ' · the list loads more as you scroll'}
          </p>
        </>
      )}
      {open && <LineDialog line={open} names={names} onClose={() => setOpen(null)} />}
    </div>
  );
}

const textOf = ({ is_removed: isRemoved, what }: LogLine) =>
  isRemoved ? 'Words removed, together with the item' : what;

function Row({ line, names }: { line?: LogLine; names: Record<string, string> }) {
  if (!line) return null;
  const [tone, label] = DECISIONS[line.decision] ?? ['neutral', line.decision];
  const at = wallClock(Date.parse(line.at));
  return (
    <span className={styles.row}>
      <time dateTime={line.at}>{at.slice(0, 10) === today() ? at.slice(11) : at.slice(5, 16)}</time>
      <span>{names[line.who] ?? line.who}</span>
      <strong data-gone={line.is_removed || undefined}>{textOf(line)}</strong>
      <Pill tone={tone} dot>
        {label}
      </Pill>
      <span>{line.deed === 'forget' ? '' : line.rule}</span>
    </span>
  );
}

function LineDialog(props: { line: LogLine; names: Record<string, string>; onClose: () => void }) {
  const { line, names, onClose } = props;
  const [, label] = DECISIONS[line.decision] ?? ['neutral', line.decision];
  const facts = [
    ['When', `${whenOf(line.at)} (${wallClock(Date.parse(line.at)).slice(11)})`],
    ['Who', names[line.who] ?? line.who],
    ['What', textOf(line)],
    ['Details', line.place],
    ['Decision', label],
    [line.deed === 'forget' ? 'Entries' : 'Rule', line.rule],
    ['Why', line.why],
  ].filter(([, text]) => text);
  return (
    <Dialog title={`Entry ${count.format(line.number)}`} onClose={onClose}>
      <dl className={styles.facts}>
        {facts.map(([name, text]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}

/** Checks the whole log, and lets somebody else check it too. */
function Proof({ onOpen }: { onOpen: (line: LogLine) => void }) {
  const [verify, { isLoading }] = useVerifyLogMutation();
  const [loadLine] = useLazyGetLogLineQuery();
  const [result, setResult] = useState<LogCheck | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const toast = useToast();

  async function check() {
    setResult(null);
    const answer = await saveWithRetry(() => verify());
    if ('data' in answer) setResult(answer.data);
    else toast({ tone: 'error', text: `Not checked. ${answer.failure.title}` });
  }

  async function show(number: number) {
    const { data, error } = await loadLine(number);
    if (data?.number === number) onOpen(data);
    else toast({ tone: 'error', text: error ? toFailure(error).title : 'This entry is gone.' });
  }

  async function save() {
    setIsSaving(true);
    const failure = await saveFile('/audit/export', 'lumi-audit-log.json');
    setIsSaving(false);
    if (failure) toast({ tone: 'error', text: `Not exported. ${failure.title}` });
  }

  const checked = result && count.format(result.checked);
  return (
    <>
      <div className={styles.top}>
        <p>Everything the assistants did, and why it was allowed.</p>
        <Button
          variant="secondary"
          icon="shield-check"
          loading={isLoading}
          onClick={() => void check()}
        >
          Verify log
        </Button>
        <Button variant="ghost" icon="download" loading={isSaving} onClick={() => void save()}>
          Export
        </Button>
      </div>
      <div role="status">
        {result?.is_whole && (
          <div className={styles.good}>
            <Icon name="circle-check" size={20} />
            <div>
              <p>
                <strong>Verified:</strong> {checked} {result.checked === 1 ? 'entry' : 'entries'}{' '}
                checked. No change found.
              </p>
              <details>
                <summary>Show this to somebody else</summary>
                <p>
                  Export the log and hand over the file. The other person runs{' '}
                  <code>python -m app verify-log lumi-audit-log.json</code> and compares the last
                  seal with this one:
                </p>
                <p>
                  <code>{result.seal}</code>
                </p>
                {result.removed > 0 && (
                  <p>
                    {count.format(result.removed)} entries have no words any more, because what they
                    were about was removed for good. Their time and decision are still checked.
                  </p>
                )}
              </details>
            </div>
          </div>
        )}
        {result && !result.is_whole && (
          <div className={styles.bad}>
            <Icon name="shield-alert" size={20} />
            <div>
              <p>
                <strong>Problem found:</strong> {result.problem}
              </p>
              <p>
                Somebody changed the file of Lumi from outside. Do not trust the log from this entry
                on. A backup or an earlier export shows what it said before.
              </p>
            </div>
            {result.number !== null && (
              <Button variant="secondary" onClick={() => void show(result.number ?? 0)}>
                Show entry
              </Button>
            )}
          </div>
        )}
      </div>
    </>
  );
}
