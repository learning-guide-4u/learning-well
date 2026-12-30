import { Fragment, useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import { lumiApi, useGetSettingsQuery, useUpdateSettingsMutation } from '@/api/lumiApi';
import {
  saveFile,
  useCountAllQuery,
  useEraseAllMutation,
  useGetAlertsQuery,
  useGetSafetyQuery,
  useGetSentQuery,
  useRevealMutation,
  useSeeAlertMutation,
} from '@/api/safetyApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppDispatch, useAppSelector } from '@/store/store';
import type { Alerts, Erased, Revealed, Sent, SentPage } from '@/types/safety';
import { showDay, today } from '@/utils/dates';
import { clearBrowser } from '@/utils/safety';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './PrivacyPage.module.scss';

const ROWS = 10;
const count = new Intl.NumberFormat();

/** What left the computer, what was unusual, and the way to take or erase everything. */
export default function PrivacyPage() {
  const { isLoading } = useGetSentQuery({ offset: 0, limit: ROWS });
  return (
    <div className={styles.page}>
      <SentCard />
      {/* Not before the list, which would push these cards down in a narrow window. */}
      {!isLoading && (
        <div className={styles.side}>
          <AlertsCard />
          <ExportCard />
          <EraseCard />
        </div>
      )}
    </div>
  );
}

// What left the computer

function SentCard() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(ROWS);
  const { data, error, isLoading, refetch } = useGetSentQuery(
    { offset: (page - 1) * size, limit: size },
    { refetchOnMountOrArgChange: true },
  );
  return (
    <section className={styles.card} aria-labelledby="sent">
      <h2 id="sent">What left your computer</h2>
      <p>
        Lumi replaces names, addresses, numbers and secrets by labels before a model reads your
        text. The same person has the same label in one chat. On your screen, the real words are put
        back.
      </p>
      <p>
        Here you see your own words. A model also reads what the assistant looked up. Open a call in{' '}
        <Link to="/usage">Usage &amp; cost</Link> to see all of it.
      </p>
      <HideSwitch />
      {isLoading && <ListSkeleton label="Loading what was sent…" rows={4} />}
      {!data && error && (
        <NotLoaded title="Could not load what was sent" error={error} onRetry={refetch} />
      )}
      {data?.total === 0 && <p>Nothing has been sent to a model yet.</p>}
      {data && data.total > 0 && (
        <>
          <ul className={styles.sent}>
            {inOnce(data.items).map(({ item, times }) => (
              <SentRow key={item.id} item={item} times={times} page={data} />
            ))}
          </ul>
          <Pagination
            total={data.total}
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
    </section>
  );
}

function HideSwitch() {
  const { data: settings } = useGetSettingsQuery();
  const [updateSettings, { isLoading }] = useUpdateSettingsMutation();
  const toast = useToast();
  const setting = settings?.find(({ name }) => name === 'hide_personal');

  async function change(value: boolean) {
    const result = await saveWithRetry(() => updateSettings({ hide_personal: value }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  return (
    <label className={styles.switch}>
      <input
        type="checkbox"
        role="switch"
        checked={setting?.value !== false}
        disabled={!setting || setting.locked || isLoading}
        onChange={(event) => void change(event.target.checked)}
      />
      Hide personal details from models
    </label>
  );
}

/** An assistant that works in steps sends the same message each time. The newest call saw most. */
function inOnce(items: Sent[]): { item: Sent; times: number }[] {
  const rows: { item: Sent; times: number }[] = [];
  for (const item of items) {
    const last = rows[rows.length - 1];
    if (
      last &&
      item.chat_id &&
      last.item.chat_id === item.chat_id &&
      last.item.text === item.text
    ) {
      last.times += 1;
    } else rows.push({ item, times: 1 });
  }
  return rows;
}

function SentRow({ item, times, page }: { item: Sent; times: number; page: SentPage }) {
  const { data: safety } = useGetSafetyQuery();
  const [reveal, { isLoading }] = useRevealMutation();
  const [shown, setShown] = useState<Revealed | null>(null);
  const [mustConfirm, setMustConfirm] = useState(false);
  const [problem, setProblem] = useState('');

  async function show(confirm: boolean) {
    if (page.may_show === 'ask' && !confirm) {
      setMustConfirm(true);
      return;
    }
    setMustConfirm(false);
    const { data, error } = await reveal({ id: item.id, confirm });
    setProblem(error ? toFailure(error).message : '');
    setShown(data ?? null);
  }

  return (
    <li>
      <p className={styles.meta}>
        {safety?.names[item.assistant] ?? item.assistant} · {item.model} · {whenOf(item.at)}
        {times > 1 && ` · in ${times} steps`}
        {item.chat_id && (
          <>
            {' · '}
            <Link to={`/chat?id=${item.chat_id}`}>Open the chat</Link>
          </>
        )}
      </p>
      <h3>The model saw</h3>
      <p className={styles.text}>
        <Labelled text={item.text} />
      </p>
      {shown && (
        <div role="status">
          <h3>You wrote</h3>
          <p className={styles.text}>{shown.text}</p>
          <dl className={styles.labels}>
            {shown.details.map(({ label, kind, value }) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  {value} <small>{kind}</small>
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      <p className={styles.row}>
        {item.hidden === 0 ? (
          <Pill>{page.is_on ? 'Nothing to hide found' : 'Nothing was hidden'}</Pill>
        ) : (
          <Pill tone="success" dot>
            {item.hidden === 1
              ? '1 personal detail hidden'
              : `${item.hidden} personal details hidden`}
          </Pill>
        )}
        {item.hidden > 0 && page.may_show !== 'block' && !mustConfirm && (
          <Button
            variant="ghost"
            icon="eye"
            loading={isLoading}
            onClick={() => (shown ? setShown(null) : void show(false))}
          >
            {shown ? 'Hide again' : 'Show what was hidden'}
          </Button>
        )}
      </p>
      {item.hidden > 0 && page.may_show === 'block' && (
        <p className={styles.meta}>
          {page.why} <Link to="/rules">See the rules</Link>
        </p>
      )}
      {mustConfirm && (
        <p className={styles.row} role="alert">
          {page.why} Is nobody else looking at your screen?
          <Button variant="secondary" onClick={() => void show(true)}>
            Show them
          </Button>
          <Button variant="ghost" onClick={() => setMustConfirm(false)}>
            Cancel
          </Button>
        </p>
      )}
      {problem && (
        <p className={styles.meta} role="alert">
          {problem}
        </p>
      )}
    </li>
  );
}

function Labelled({ text }: { text: string }) {
  return text
    .split(/(\[[A-Z_]+_\d+[ab]?\])/)
    .map((part, index) =>
      index % 2 ? <mark key={index}>{part}</mark> : <Fragment key={index}>{part}</Fragment>,
    );
}

// Alerts

const REVIEW: Record<string, string> = { spend: '/usage', files: '/audit?decision=blocked' };

function AlertsCard() {
  const { data } = useGetAlertsQuery(undefined, { refetchOnMountOrArgChange: true });
  const { data: safety } = useGetSafetyQuery();
  const [see] = useSeeAlertMutation();
  const [isLong, setIsLong] = useState(false);
  const items = data?.items ?? [];
  const unseen = items.filter((item) => !item.seen_at);
  const shown = isLong ? items : unseen;
  return (
    <section className={styles.card} aria-labelledby="alerts">
      <h2 id="alerts">Alerts</h2>
      {data && shown.length === 0 && (
        <p>Nothing unusual. Lumi watches what the assistants spend and how many files they read.</p>
      )}
      <ul className={styles.alerts}>
        {shown.map(({ id, kind, title, detail, created_at: at, seen_at: seenAt }) => (
          <li key={id} data-seen={seenAt ? true : undefined}>
            <Icon name="triangle-alert" size={18} />
            <div>
              <strong>{title}</strong>
              <p>
                {detail} · {whenOf(at)}
              </p>
              <p className={styles.row}>
                <Link to={REVIEW[kind] ?? '/audit'} aria-label={`Review: ${title}`}>
                  Review
                </Link>
                {!seenAt && (
                  <Button
                    variant="ghost"
                    icon="check"
                    aria-label={`Got it: ${title}`}
                    onClick={() => void see(id)}
                  >
                    Got it
                  </Button>
                )}
              </p>
            </div>
          </li>
        ))}
      </ul>
      {items.length > unseen.length && (
        <Button variant="ghost" aria-expanded={isLong} onClick={() => setIsLong(!isLong)}>
          {isLong ? 'Show only new alerts' : `Show ${items.length - unseen.length} earlier alerts`}
        </Button>
      )}
      {data && data.files.length > 0 && <FilesTable files={data.files} names={safety?.names} />}
    </section>
  );
}

function FilesTable({ files, names }: { files: Alerts['files']; names?: Record<string, string> }) {
  return (
    <details>
      <summary>Files read in the last 7 days</summary>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Who</th>
            <th scope="col">Files</th>
            <th scope="col">Blocked</th>
          </tr>
        </thead>
        <tbody>
          {files.map(({ day, who, files: read, blocked }) => (
            <tr key={day + who}>
              <td>{showDay(day, { weekday: 'short', day: 'numeric', month: 'short' })}</td>
              <td>{who === 'files' ? 'File access' : (names?.[who] ?? who)}</td>
              <td>{count.format(read)}</td>
              <td>{count.format(blocked)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

// Leaving

function ExportCard() {
  const [isBusy, setIsBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [isDone, setIsDone] = useState(false);

  async function save() {
    setIsBusy(true);
    setIsDone(false);
    const failure = await saveFile('/export', `lumi-export-${today()}.zip`);
    setIsBusy(false);
    setProblem(failure ? `${failure.title} ${failure.message}` : '');
    setIsDone(!failure);
  }

  return (
    <section className={styles.card} aria-labelledby="export">
      <h2 id="export">Take my data with me</h2>
      <p>
        Everything that Lumi stores, as one zip file. You can read it without Lumi, or go on with it
        on another computer. It is not locked, so keep it in a safe place.
      </p>
      <Button variant="secondary" icon="download" loading={isBusy} onClick={() => void save()}>
        Export my data
      </Button>
      <p role="status">
        {isBusy && 'Collecting everything. This can take a minute.'}
        {isDone && 'Done. The file is in your downloads.'}
      </p>
      {problem && (
        <Notice tone="error" icon="circle-alert" title="Not exported.">
          {problem}
        </Notice>
      )}
    </section>
  );
}

function EraseCard() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [isOpen, setIsOpen] = useState(false);
  const [erased, setErased] = useState<Erased | null>(null);
  return (
    <section className={styles.card} aria-labelledby="erase">
      <h2 id="erase">Erase my data</h2>
      <p>
        Removes all items, chats, memory, indexes, backups and logs from this computer. This cannot
        be undone.
      </p>
      <div role="status">
        {erased?.left.length === 0 && (
          <p className={styles.good}>
            <Icon name="circle-check" /> Everything is erased. {count.format(erased.files)} files
            were overwritten and deleted. Then Lumi looked for {count.format(erased.samples)} pieces
            of your data in {count.format(erased.searched)} files and found none.
          </p>
        )}
      </div>
      {erased && erased.left.length > 0 && (
        <Notice tone="error" icon="triangle-alert" title="Not everything is gone.">
          Something of your data is still in: {erased.left.join(', ')}. Close the program that has
          this file open, or delete it yourself. Then erase again.
        </Notice>
      )}
      <Button
        variant="danger"
        icon="trash-2"
        disabled={isOffline}
        onClick={() => {
          setErased(null);
          setIsOpen(true);
        }}
      >
        Erase everything…
      </Button>
      {isOpen && <EraseDialog onClose={() => setIsOpen(false)} onErased={setErased} />}
    </section>
  );
}

const THINGS: [string, string, string][] = [
  ['tasks', 'task', 'tasks'],
  ['notes', 'note', 'notes'],
  ['events', 'event', 'events'],
  ['chats', 'chat', 'chats'],
  ['memories', 'memory', 'memories'],
  ['reminders', 'reminder', 'reminders'],
  ['projects', 'project', 'projects'],
  ['runs', 'run of an assistant', 'runs of assistants'],
  ['backups', 'backup', 'backups'],
  ['log_entries', 'log entry', 'log entries'],
];

interface EraseDialogProps {
  onClose: () => void;
  onErased: (result: Erased) => void;
}

function EraseDialog({ onClose, onErased }: EraseDialogProps) {
  const dispatch = useAppDispatch();
  const { data } = useCountAllQuery(undefined, { refetchOnMountOrArgChange: true });
  const [erase, { isLoading }] = useEraseAllMutation();
  const [typed, setTyped] = useState('');
  const [problem, setProblem] = useState('');
  const canErase = data !== undefined && typed === data.word;
  const found = THINGS.flatMap(([key, one, many]) => {
    const number = data?.counts[key] ?? 0;
    return number ? [`${count.format(number)} ${number === 1 ? one : many}`] : [];
  });

  async function start(event: SyntheticEvent) {
    event.preventDefault();
    if (!canErase || isLoading) return;
    // Sent only once. Another try could erase what was written since.
    const { data: result, error } = await erase(typed);
    if (!result) {
      const { title, message } = toFailure(error);
      setProblem(`${title} ${message}`);
      return;
    }
    clearBrowser();
    onErased(result);
    onClose();
    // Nothing that was loaded before may stay on a screen.
    dispatch(lumiApi.util.invalidateTags(['Settings', 'Records', 'Record', 'Files', 'Work', 'Messages', 'Models', 'Usage', 'Documents', 'Contradictions', 'Quality', 'Runs', 'Memories', 'Safety', 'Approvals', 'Rules'])); // prettier-ignore
  }

  return (
    <Dialog title="Erase all your data?" onClose={isLoading ? () => undefined : onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void start(event)}>
        <p>
          This removes {found.length ? found.join(', ') : 'everything'}, the index of your
          documents, your rules and your settings from this computer.{' '}
          <strong>It cannot be undone.</strong>
        </p>
        <p>
          Your own documents stay where they are, and so does your key. What models have already
          read is not on this computer.
        </p>
        {problem && (
          <Notice tone="error" icon="circle-alert" title="Something went wrong.">
            {problem}
          </Notice>
        )}
        <FormField
          label={`Type ${data?.word ?? 'ERASE'} to confirm`}
          value={typed}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          disabled={isLoading}
          data-autofocus
          onChange={(event) => setTyped(event.target.value)}
        />
        <div className={styles.row}>
          <Button variant="secondary" disabled={isLoading} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="danger" disabled={!canErase} loading={isLoading}>
            Erase everything
          </Button>
        </div>
        <p role="status">
          {isLoading && 'Erasing, and then looking whether anything is left. Do not close Lumi.'}
        </p>
      </form>
    </Dialog>
  );
}
