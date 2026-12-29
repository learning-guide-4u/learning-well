import { useState } from 'react';
import {
  useCancelJobMutation,
  useGetJobsQuery,
  usePauseJobsMutation,
  useRetryJobMutation,
} from '@/api/workApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Job, JobStatus } from '@/types/work';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { explainJob, kindOf, percentOf, STATUS, timeLeft, whenOf } from '@/utils/work';
import styles from './JobsPage.module.scss';

const TABS = {
  All: [],
  Running: ['running'],
  Waiting: ['waiting'],
  Failed: ['retrying', 'failed'],
  Finished: ['done', 'cancelled', 'dropped'],
  'Dead list': ['failed'],
} satisfies Record<string, JobStatus[]>;
type Tab = keyof typeof TABS;
const TAB_NAMES = Object.keys(TABS) as Tab[];

const NOTHING: Record<Tab, string> = {
  All: 'Imports, reminders and the daily briefing appear here.',
  Running: 'Nothing runs in the background now.',
  Waiting: 'No job waits for its turn.',
  Failed: 'No job has a problem.',
  Finished: 'No job is finished yet.',
  'Dead list': 'A job that fails five times comes here, and then rests until you decide.',
};
const PRIORITIES = { high: 'High', medium: 'Normal', low: 'Low' } as const;

const startOfToday = () => new Date(new Date().setHours(0, 0, 0, 0)).toISOString();

/** What Lumi does in the background: waiting, running, failed and finished jobs. */
export default function JobsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [tab, setTab] = useState<Tab>('All');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [since] = useState(startOfToday);
  // The live feed brings the news. This is only for the case that the feed has a problem.
  const { data, error, isLoading, refetch } = useGetJobsQuery(
    { status: TABS[tab], since, offset: (page - 1) * size, limit: size },
    { refetchOnMountOrArgChange: true, pollingInterval: 15_000, skipPollingIfUnfocused: true },
  );
  const showSkeleton = useSkeleton(isLoading);
  const isMoving = data?.jobs.some(({ status }) => status === 'running' || status === 'retrying');
  const now = useNow(isMoving ? 1_000 : 60_000);
  const [pauseJobs, { isLoading: isPausing }] = usePauseJobsMutation();
  const [cancelJob] = useCancelJobMutation();
  const [retryJob] = useRetryJobMutation();
  const toast = useToast();

  if (showSkeleton) return <ListSkeleton label="Loading the jobs…" />;
  if (!data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load the jobs"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  async function run(work: () => Promise<{ data?: unknown; error?: unknown }>, problem: string) {
    const result = await saveWithRetry(work);
    if ('failure' in result) toast({ tone: 'error', text: `${problem} ${result.failure.title}` });
  }

  const { counts } = data;
  const isPaused = data.paused.length > 0;
  const { waiting = 0, retrying = 0, failed = 0, done = 0 } = counts;
  const numbers = [
    ['Running', data.places_in_use, `of ${data.places} allowed`],
    ['Waiting', waiting, ''],
    ['Failed', retrying + failed, `${retrying} trying again · ${failed} gave up`],
    ['Finished today', done, ''],
  ] as const;

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Background work. You can keep using Lumi while it runs.</p>
        <Button
          variant="secondary"
          icon={isPaused ? 'play' : 'pause'}
          loading={isPausing}
          disabled={isOffline}
          onClick={() =>
            void run(
              () => pauseJobs(isPaused ? [] : ['briefing', 'import', 'index']),
              'Not changed.',
            )
          }
        >
          {isPaused ? 'Start new jobs again' : 'Pause new jobs'}
        </Button>
      </div>
      {isPaused && (
        <ListNotice icon="pause">
          Imports, indexing and the briefing do not start for now. Reminders still ring.
        </ListNotice>
      )}
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      <dl className={styles.numbers}>
        {numbers.map(([name, value, detail]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <strong>{value}</strong> {detail}
            </dd>
          </div>
        ))}
      </dl>
      <SegmentedControl
        label="Which jobs"
        options={TAB_NAMES}
        value={tab}
        onChange={(value) => {
          setTab(value);
          setPage(1);
        }}
      />
      {data.jobs.length === 0 ? (
        <ListState image={emptyList} title="No jobs here">
          {NOTHING[tab]}
        </ListState>
      ) : (
        <>
          {/* Can be scrolled sideways in a narrow window, so the keyboard must reach it. */}
          <div className={styles.card} role="region" aria-label="Jobs" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">What</th>
                  <th scope="col">Priority</th>
                  <th scope="col">Status</th>
                  <th scope="col">Progress</th>
                  <th scope="col">Tries</th>
                  <th scope="col">
                    <span className="visually-hidden">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.jobs.map((job) => (
                  <Row
                    key={job.id}
                    job={job}
                    now={now}
                    canAct={!isOffline}
                    onCancel={() => run(() => cancelJob(job.id), 'Not cancelled.')}
                    onRetry={() => run(() => retryJob(job.id), 'Not started.')}
                  />
                ))}
              </tbody>
            </table>
          </div>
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
    </div>
  );
}

interface RowProps {
  job: Job;
  now: number;
  canAct: boolean;
  onCancel: () => Promise<void>;
  onRetry: () => Promise<void>;
}

function Row({ job, now, canAct, onCancel, onRetry }: RowProps) {
  const [isBusy, setIsBusy] = useState(false);
  const [tone, status] = STATUS[job.status];
  const explained = explainJob(job, now);
  const left = timeLeft(job, now);
  const canCancel = ['waiting', 'running', 'retrying'].includes(job.status);
  const canRetry = ['failed', 'retrying', 'cancelled'].includes(job.status);

  async function act(work: () => Promise<void>) {
    setIsBusy(true);
    await work();
    setIsBusy(false);
  }

  return (
    <tr>
      <th scope="row">
        <strong>
          {kindOf(job)} · {job.title}
        </strong>
        <p>
          {whenOf(job.finished_at ?? job.started_at ?? job.due_at, now)}
          {explained && ` · ${explained}`}
        </p>
      </th>
      <td data-label="Priority">{PRIORITIES[job.priority]}</td>
      <td>
        <Pill tone={tone} dot>
          {status}
        </Pill>
      </td>
      <td data-empty={job.status === 'running' && job.total > 0 ? undefined : true}>
        {job.status === 'running' && job.total > 0 ? (
          <>
            <progress aria-label={`Progress of ${job.title}`} max={job.total} value={job.done} />{' '}
            {percentOf(job.done, job.total)}%{left && <small>{left}</small>}
          </>
        ) : (
          '—'
        )}
      </td>
      <td data-label="Tries">
        {job.tries} of {job.most_tries}
      </td>
      <td>
        {canRetry && (
          <Button
            variant="secondary"
            aria-label={`Retry ${job.title}`}
            loading={isBusy}
            disabled={!canAct}
            onClick={() => void act(onRetry)}
          >
            Retry
          </Button>
        )}
        {canCancel && (
          <Button
            variant="ghost"
            aria-label={`Cancel ${job.title}`}
            loading={isBusy}
            disabled={!canAct}
            onClick={() => void act(onCancel)}
          >
            Cancel
          </Button>
        )}
      </td>
    </tr>
  );
}
