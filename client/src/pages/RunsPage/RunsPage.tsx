import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import {
  useChangeRunMutation,
  useGetRunQuery,
  useGetRunsQuery,
  useRemoveRunMutation,
} from '@/api/runsApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { AgainDialog, RunPanel } from '@/components/organisms/RunPanel/RunPanel';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { OpenRun, Run, RunKind, Step } from '@/types/runs';
import { modelName, showSeconds, showUsd } from '@/utils/money';
import {
  explainLevel,
  inLevels,
  isActive,
  linkToResult,
  RUN_KINDS,
  RUN_STATUS,
  STEP_STATUS,
} from '@/utils/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { CompareRuns } from './CompareRuns';
import styles from './RunsPage.module.scss';

/** The live feed brings the news. This is only for the case that the feed has a problem. */
const LIVE = {
  refetchOnMountOrArgChange: true,
  pollingInterval: 15_000,
  skipPollingIfUnfocused: true,
};
const KINDS = ['all', 'meeting', 'slides', 'email'] as const;

/** Every run of an assistant, one run with its steps, or two runs side by side. */
export default function RunsPage() {
  const [address] = useSearchParams();
  const [id, one, two] = ['id', 'one', 'two'].map((name) => address.get(name));
  if (one && two) return <CompareRuns one={one} two={two} />;
  return id ? <OneRun key={id} id={id} /> : <AllRuns />;
}

function AllRuns() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [kind, setKind] = useState<(typeof KINDS)[number]>('all');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const now = useNow();
  const { data, error, isLoading, refetch } = useGetRunsQuery(
    { ...(kind !== 'all' && { kind }), offset: (page - 1) * size, limit: size },
    LIVE,
  );
  const showSkeleton = useSkeleton(isLoading);
  const [removed, setRemoved] = useState<Run | null>(null);

  return (
    <div className={styles.page}>
      <p>
        Each time an assistant works on something, it is a run. You can look at its steps, go on
        after a failure, or do it again in another way.
      </p>
      {(isOffline || (data && error)) && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      <SegmentedControl
        label="Which runs"
        options={KINDS}
        describe={(name) => (name === 'all' ? 'All' : RUN_KINDS[name as RunKind])}
        value={kind}
        onChange={(name) => {
          setKind(name);
          setPage(1);
        }}
      />
      {showSkeleton ? (
        <ListSkeleton label="Loading the runs…" />
      ) : !data ? (
        error && <NotLoaded title="Could not load the runs" error={error} onRetry={refetch} />
      ) : data.runs.length === 0 ? (
        <ListState image={emptyList} title="No runs yet">
          Start with a transcript in <Link to="/meetings">Meeting notes</Link>, or with a
          presentation or an email in <Link to="/drafts">Slides &amp; email</Link>.
        </ListState>
      ) : (
        <>
          <div className={styles.table} role="region" aria-label="Runs" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">What</th>
                  <th scope="col">Assistant</th>
                  <th scope="col">Status</th>
                  <th scope="col">When</th>
                  <th scope="col">
                    <span className="visually-hidden">Delete</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.runs.map((run) => {
                  const [tone, label] = RUN_STATUS[run.status];
                  return (
                    <tr key={run.id}>
                      <th scope="row">
                        <Link to={`/runs?id=${run.id}`}>{run.title}</Link>
                        <small>
                          {[!run.is_main && 'Replay', run.about].filter(Boolean).join(' · ')}
                        </small>
                      </th>
                      <td>{RUN_KINDS[run.kind]}</td>
                      <td>
                        <Pill tone={tone} dot>
                          {label}
                        </Pill>
                      </td>
                      <td>{whenOf(run.created_at, now)}</td>
                      <td>
                        <Button
                          variant="ghost"
                          icon="trash-2"
                          aria-label={`Delete “${run.title}”, ${whenOf(run.created_at, now)}`}
                          disabled={isOffline}
                          onClick={() => setRemoved(run)}
                        />
                      </td>
                    </tr>
                  );
                })}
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
      {removed && <RemoveDialog run={removed} onClose={() => setRemoved(null)} />}
    </div>
  );
}

function RemoveDialog({ run, onClose }: { run: Run; onClose: () => void }) {
  const [removeRun, { isLoading }] = useRemoveRunMutation();
  const toast = useToast();

  async function remove() {
    const result = await saveWithRetry(() => removeRun(run.id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not deleted. ${result.failure.title}` });
    } else onClose();
  }

  return (
    <Dialog title="Delete this run?" onClose={onClose}>
      <div className={styles.dialog}>
        <p>
          “{run.title}” is deleted for good{run.is_main && ', with all its replays'}. Tasks that
          came from it stay.
        </p>
        <div className={styles.actions}>
          <Button variant="danger" icon="trash-2" loading={isLoading} onClick={() => void remove()}>
            Delete
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function OneRun({ id }: { id: string }) {
  const { data, error, isLoading, refetch } = useGetRunQuery(id, LIVE);
  const showSkeleton = useSkeleton(isLoading);
  if (showSkeleton) return <ListSkeleton label="Loading the run…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load this run" error={error} onRetry={refetch} />
    ) : null;
  }
  return <Timeline open={data} />;
}

function Timeline({ open }: { open: OpenRun }) {
  const { run, steps, family } = open;
  const [chosen, setChosen] = useState('');
  const now = useNow();
  const [tone, label] = RUN_STATUS[run.status];
  // Until the user chooses one, the step that needs attention is open.
  const step =
    steps.find(({ key }) => key === chosen) ??
    steps.find(({ status }) => status === 'failed') ??
    steps[0];
  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <Link to="/runs">
          <Icon name="arrow-left" /> All runs
        </Link>
        <h2>{run.title}</h2>
        <Pill tone={tone} dot>
          {label}
        </Pill>
        <p>
          {RUN_KINDS[run.kind]} · {whenOf(run.created_at, now)} · {showSeconds(open.ms)} of work ·{' '}
          {showUsd(open.usd)}
        </p>
        {open.result !== null && <Link to={linkToResult(run)}>Open the result</Link>}
      </div>
      <RunPanel open={open} isOnSteps />
      <div className={styles.columns}>
        <ol className={styles.timeline} aria-label="Steps">
          {inLevels(steps).map((group) => (
            <li key={group[0]?.key}>
              <ul>
                {group.map((item) => (
                  <li key={item.key}>
                    <StepCard
                      step={item}
                      isOpen={item.key === step?.key}
                      onOpen={() => setChosen(item.key)}
                    />
                  </li>
                ))}
              </ul>
              {explainLevel(group) && <p>{explainLevel(group)}</p>}
            </li>
          ))}
        </ol>
        <div className={styles.side}>
          {step && <StepDetails key={step.key} open={open} step={step} />}
          {family.length > 1 && <Family runs={family} openId={run.id} />}
        </div>
      </div>
    </div>
  );
}

function StepCard({ step, isOpen, onOpen }: { step: Step; isOpen: boolean; onOpen: () => void }) {
  const [tone, label] = STEP_STATUS[step.status];
  const cost = Number(step.usd) > 0 && showUsd(step.usd);
  const about = step.is_copied
    ? 'taken over from before'
    : step.status === 'paused'
      ? 'waits for the failed step'
      : [step.ms > 0 && showSeconds(step.ms), cost].filter(Boolean).join(' · ');
  return (
    <button type="button" className={styles.step} aria-pressed={isOpen} onClick={onOpen}>
      <strong>{step.title}</strong>
      <span>{about || '–'}</span>
      <Pill tone={tone} dot={step.status !== 'running'}>
        {step.status === 'running' && <Icon name="loader" size={12} spin />}
        {label}
      </Pill>
    </button>
  );
}

function StepDetails({ open: { run, given }, step }: { open: OpenRun; step: Step }) {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [changeRun, { isLoading }] = useChangeRunMutation();
  const [again, setAgain] = useState<'' | 'all' | 'from'>('');
  const navigate = useNavigate();
  const toast = useToast();
  const cannot = isOffline || isActive(run);
  const canResume = step.status === 'failed' || step.status === 'paused';

  async function resume() {
    const result = await saveWithRetry(() => changeRun({ id: run.id, what: 'resume' }));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not possible. ${result.failure.message}` });
    }
  }

  return (
    <section className={styles.card} aria-label={`Step: ${step.title}`}>
      <h3>{step.title}</h3>
      <p>
        {step.tries === 1 ? 'One try' : `${step.tries} tries`}
        {step.model && ` · ${modelName(step.model)}`}
      </p>
      {step.problem && (
        <>
          <h4>{step.status === 'failed' ? 'Error' : 'Why it waits'}</h4>
          <p data-tone={step.status === 'failed' ? 'error' : undefined}>
            {step.problem}
            {step.is_temporary && ' This can go away by itself.'}
          </p>
        </>
      )}
      {given && step.status !== 'done' && (
        <>
          <h4>Input (first lines)</h4>
          <pre>{given}</pre>
        </>
      )}
      {step.made && (
        <>
          <h4>What came out</h4>
          <pre>{step.made}</pre>
        </>
      )}
      <div className={styles.actions}>
        {canResume && run.status !== 'done' && (
          <Button icon="play" disabled={cannot} loading={isLoading} onClick={() => void resume()}>
            Resume from here
          </Button>
        )}
        <Button
          variant="secondary"
          icon="refresh-cw"
          disabled={cannot}
          onClick={() => setAgain('all')}
        >
          Replay run
        </Button>
        <Button
          variant="secondary"
          icon="git-branch"
          disabled={cannot}
          onClick={() => setAgain('from')}
        >
          Branch with changes
        </Button>
      </div>
      {again && (
        <AgainDialog
          run={run}
          {...(again === 'from' && { from: step })}
          onStarted={({ id }) => void navigate(`/runs?id=${id}`)}
          onClose={() => setAgain('')}
        />
      )}
    </section>
  );
}

/** The first run and its replays. Each one can be put beside the open one. */
function Family({ runs, openId }: { runs: Run[]; openId: string }) {
  const now = useNow();
  return (
    <section className={styles.card} aria-label="This run and its replays">
      <h3>Runs of the same input</h3>
      <ul className={styles.family}>
        {runs.map((run, index) => {
          const name = index === 0 ? 'First run' : `Replay ${index}`;
          return (
            <li key={run.id}>
              {run.id === openId ? (
                <strong>{name}</strong>
              ) : (
                <Link to={`/runs?id=${run.id}`}>{name}</Link>
              )}
              <span>
                {whenOf(run.created_at, now)}
                {run.is_main && ' · main result'}
                {run.settings.wish && index > 0 && ` · “${run.settings.wish}”`}
              </span>
              {run.id !== openId && (
                <Link to={`/runs?one=${openId}&two=${run.id}`} aria-label={`Compare with ${name}`}>
                  Compare
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
