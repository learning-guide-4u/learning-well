import { useState, type SyntheticEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import {
  useGetMeetingsQuery,
  useGetRunQuery,
  useGetRunsQuery,
  useStartRunMutation,
} from '@/api/runsApi';
import emptyInbox from '@/assets/illustrations/ill-empty-inbox.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { AgainDialog, RunPanel } from '@/components/organisms/RunPanel/RunPanel';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { Meeting, MeetingAction, Meetings, OpenRun, Quote, Run } from '@/types/runs';
import { showDay, today } from '@/utils/dates';
import { initials, isActive, RUN_STATUS } from '@/utils/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './MeetingsPage.module.scss';

const FRESH = { refetchOnMountOrArgChange: true };
const FIRST = 5;
const LONGEST = 400_000;
const shortDay = (day: string) => showDay(day, { day: 'numeric', month: 'short' });

/** Turns the transcript of a meeting into decisions, tasks and trends. */
export default function MeetingsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [address] = useSearchParams();
  const navigate = useNavigate();
  const [limit, setLimit] = useState(FIRST);
  const [isAdding, setIsAdding] = useState(false);
  const { data, error, isLoading, refetch } = useGetRunsQuery(
    { kind: 'meeting', only_main: true, limit },
    FRESH,
  );
  const { data: overview } = useGetMeetingsQuery(undefined, FRESH);
  const showSkeleton = useSkeleton(isLoading);
  if (showSkeleton) return <ListSkeleton label="Loading the meetings…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load the meetings" error={error} onRetry={refetch} />
    ) : null;
  }

  const { runs, total } = data;
  const openId = address.get('id') ?? runs[0]?.id;
  const add = (
    <Button icon="upload" disabled={isOffline} onClick={() => setIsAdding(true)}>
      Choose transcript
    </Button>
  );
  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Turn a transcript into decisions, tasks and trends.</p>
        {runs.length > 0 && add}
      </div>
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This page may be out of date. Lumi tries again.</ListNotice>
      )}
      {!openId ? (
        <ListState image={emptyInbox} title="No meetings yet" action={add}>
          Paste the transcript of a meeting, or choose the file. Lumi finds what was decided and who
          does what, and adds it to your tasks.
        </ListState>
      ) : (
        <div className={styles.columns}>
          <nav className={styles.card} aria-label="Meetings">
            <h2>Pick a meeting</h2>
            <ul className={styles.meetings}>
              {runs.map((run) => (
                <li key={run.id}>
                  <Link
                    to={`/meetings?id=${run.id}`}
                    aria-current={run.id === openId ? 'page' : undefined}
                  >
                    <strong>{run.title}</strong>
                    <span>{run.about || RUN_STATUS[run.status][1]}</span>
                  </Link>
                </li>
              ))}
            </ul>
            {total > runs.length && limit < 100 && (
              <Button variant="ghost" onClick={() => setLimit(100)}>
                Show all {total}
              </Button>
            )}
          </nav>
          <OneMeeting key={openId} id={openId} />
          {overview && <Overview {...overview} />}
        </div>
      )}
      {isAdding && (
        <AddDialog
          onStarted={({ id }) => void navigate(`/meetings?id=${id}`)}
          onClose={() => setIsAdding(false)}
        />
      )}
    </div>
  );
}

/** What comes up in many meetings, and the promises that are still open. */
function Overview({ trends, projects, promises }: Meetings) {
  if (trends.length + projects.length + promises.length === 0) return null;
  const count = trends[0]?.of ?? projects[0]?.of;
  return (
    <aside className={styles.card} aria-label="Over many meetings">
      {count && (
        <>
          <h2>Trend over {count} meetings</h2>
          <ul className={styles.list}>
            {trends.map(({ topic, text, is_open: isOpen }) => (
              <li key={topic} data-open={isOpen || undefined}>
                <strong>{topic}</strong> {text}
              </li>
            ))}
            {projects.map(({ name, meetings, of }) => (
              <li key={name}>
                <strong>{name}</strong> was a subject in {meetings} of {of} meetings.
              </li>
            ))}
          </ul>
        </>
      )}
      {promises.length > 0 && (
        <>
          <h2>Still open</h2>
          <ul className={styles.list}>
            {promises.map((item) => (
              <li key={item.task_id}>
                <Link to={`/tasks?task=${item.task_id}`}>{item.title}</Link>
                <small>
                  {item.owner || 'No owner'} · since {shortDay(item.since)}
                  {item.due && ` · due ${shortDay(item.due)}`}
                  {item.meetings.length > 1 && ` · in ${item.meetings.length} meetings`}
                </small>
              </li>
            ))}
          </ul>
        </>
      )}
    </aside>
  );
}

function OneMeeting({ id }: { id: string }) {
  const { data, error, isLoading, refetch } = useGetRunQuery(id, {
    ...FRESH,
    pollingInterval: 15_000,
    skipPollingIfUnfocused: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  if (showSkeleton) return <ListSkeleton label="Loading the meeting…" />;
  if (data) return <Result open={data as OpenRun<Meeting>} />;
  return error ? (
    <NotLoaded title="Could not load this meeting" error={error} onRetry={refetch} />
  ) : (
    <div />
  );
}

function Result({ open }: { open: OpenRun<Meeting> }) {
  const { run, result } = open;
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [isAgain, setIsAgain] = useState(false);
  const navigate = useNavigate();
  return (
    <div className={styles.result}>
      <div className={styles.top}>
        <div>
          <h2>{run.title}</h2>
          <p>{run.about}</p>
        </div>
        <span>
          <Link to={`/runs?id=${run.id}`}>Steps</Link>
          <Button
            variant="secondary"
            icon="refresh-cw"
            disabled={isOffline || isActive(run)}
            onClick={() => setIsAgain(true)}
          >
            Run again
          </Button>
        </span>
      </div>
      <RunPanel open={open} />
      {result && <Notes {...result} />}
      {isAgain && (
        <AgainDialog
          run={run}
          onStarted={(next) => void navigate(`/meetings?id=${next.id}`)}
          onClose={() => setIsAgain(false)}
        />
      )}
    </div>
  );
}

function Notes({ summary, decisions, actions, closed, topics, people, open_problems }: Meeting) {
  const byLine = new Map<number, Quote>();
  for (const { quotes } of [...decisions, ...actions, ...topics, ...closed]) {
    for (const quote of quotes) byLine.set(quote.line, quote);
  }
  const quotes = [...byLine.values()].sort((one, two) => one.line - two.line);
  return (
    <>
      {summary && (
        <section className={styles.card} aria-label="Summary">
          <h3>Summary</h3>
          <p>{summary}</p>
        </section>
      )}
      {open_problems.length > 0 && (
        <ListNotice icon="triangle-alert">
          The last check still found something. Look at it yourself: {open_problems.join(' ')}
        </ListNotice>
      )}
      <section className={styles.card} aria-label="Decisions and actions">
        <h3>Decisions and actions</h3>
        {decisions.length + actions.length === 0 ? (
          <p>Nothing was decided or promised in this meeting.</p>
        ) : (
          <ul className={styles.items}>
            {decisions.map(({ text }) => (
              <li key={text}>
                <Icon name="check" />
                <div>
                  <strong>{text}</strong>
                </div>
                <Pill>Decision</Pill>
              </li>
            ))}
            {actions.map((action, index) => (
              <Action key={index} action={action} />
            ))}
          </ul>
        )}
        {closed.length > 0 && (
          <ul className={styles.items}>
            {closed.map((item) => (
              <li key={item.task_id}>
                <Icon name="circle-check" />
                <div>
                  <Link to={`/tasks?task=${item.task_id}`}>{item.title}</Link>
                  <small>Somebody said that this is done. Finish the task if you agree.</small>
                </div>
                <Pill tone="success">Said to be done</Pill>
              </li>
            ))}
          </ul>
        )}
      </section>
      {quotes.length > 0 && (
        <section className={styles.card} aria-label="Who said what">
          <h3>Who said what</h3>
          <ul className={styles.quotes}>
            {quotes.map(({ line, who, at, text }) => (
              <li key={line}>
                <span aria-hidden="true">{initials(who) || '?'}</span>
                <div>
                  <strong>{who || 'Unknown'}</strong> <small>{at || `line ${line}`}</small>
                  <q>{text}</q>
                </div>
              </li>
            ))}
          </ul>
          {people.length > 0 && (
            <p>
              Spoke:{' '}
              {people
                .map(({ name, times }) => `${name} (${times === 1 ? 'once' : `${times} times`})`)
                .join(', ')}
            </p>
          )}
        </section>
      )}
    </>
  );
}

function Action({ action }: { action: MeetingAction }) {
  const { title, owner, due, is_sure: isSure, state, task_id: taskId, quotes } = action;
  const proof = quotes[0];
  const isThere = taskId && state !== 'deleted';
  return (
    <li>
      <Icon name="list-checks" />
      <div>
        {isThere ? <Link to={`/tasks?task=${taskId}`}>{title}</Link> : <strong>{title}</strong>}
        <small>
          {owner || 'No owner'}
          {due && ` · due ${shortDay(due)}`}
          {!isSure && ' · not said clearly, so check it'}
          {proof && ` · from line ${proof.line}`}
        </small>
      </div>
      {state === 'followed' ? (
        <Pill dot>Already in Tasks</Pill>
      ) : state === 'deleted' ? (
        <Pill>Task was deleted</Pill>
      ) : state ? (
        <Pill tone="success" dot>
          Added to Tasks
        </Pill>
      ) : (
        <Pill>Not in Tasks</Pill>
      )}
    </li>
  );
}

function AddDialog({ onStarted, onClose }: { onStarted: (run: Run) => void; onClose: () => void }) {
  const [saveId] = useState(() => crypto.randomUUID());
  const [startRun, { isLoading }] = useStartRunMutation();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isMissing, setIsMissing] = useState(false);
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const toast = useToast();

  async function read(file: File | undefined) {
    if (!file) return;
    setText((await file.text()).slice(0, LONGEST));
    if (!title) setTitle(file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '));
  }

  async function start(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLoading) return;
    const day = String(new FormData(event.currentTarget).get('day')) || today();
    setIsMissing(!text.trim());
    if (!text.trim()) return;
    const result = await saveWithRetry(() =>
      startRun({ kind: 'meeting', save_id: saveId, title: title.trim(), text, day }),
    );
    if ('failure' in result) {
      setFailure(result.failure);
      return;
    }
    if (result.data.is_known) {
      toast({ text: 'You had this transcript before. This is its result.' });
    }
    onClose();
    onStarted(result.data.run);
  }

  return (
    <Dialog title="Read a transcript" onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void start(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not started.">
            {failure.title} {failure.message}{' '}
            {failure.fields.map(({ message }) => message).join(' ')}
          </Notice>
        )}
        <FormField label="File" help="Text, Markdown, or subtitles from Teams, Zoom or Meet.">
          {(control) => (
            <input
              {...control}
              type="file"
              accept=".txt,.md,.vtt,.srt,text/plain"
              data-autofocus
              onChange={(event) => void read(event.target.files?.[0])}
            />
          )}
        </FormField>
        <FormField
          label="Or paste the text"
          error={isMissing ? 'Choose a file or paste the text.' : undefined}
        >
          {(control) => (
            <TextArea
              {...control}
              rows={7}
              value={text}
              maxLength={LONGEST}
              placeholder="Rohan: I can own the switch…"
              onChange={(event) => setText(event.target.value)}
            />
          )}
        </FormField>
        <div className={styles.pair}>
          <FormField
            label="Name of the meeting"
            value={title}
            maxLength={200}
            autoComplete="off"
            onChange={(event) => setTitle(event.target.value)}
          />
          <FormField
            label="Day"
            name="day"
            type="date"
            defaultValue={today()}
            help="So that “by Friday” becomes a date."
          />
        </div>
        <div className={styles.actions}>
          <Button type="submit" icon="sparkles" loading={isLoading}>
            Find decisions and tasks
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
