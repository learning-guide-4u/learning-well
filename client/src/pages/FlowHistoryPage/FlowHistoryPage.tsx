import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import {
  useGetVersionsQuery,
  useRestoreVersionMutation,
  useUpdateRecordMutation,
} from '@/api/lumiApi';
import {
  useCheckWorkflowQuery,
  useCompareFlowsQuery,
  useGetFlowRunsQuery,
  useGetWorkflowQuery,
  useGetWorkflowsQuery,
} from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { FlowRunView } from '@/components/organisms/FlowRun/FlowRunView';
import { StartFlow } from '@/components/organisms/FlowRun/StartFlow';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Version } from '@/types/api';
import type { Difference, FlowRun, Workflow } from '@/types/workflows';
import { showUsd } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { FLOW_STATUS, startedBy, TRIGGER_KINDS } from '@/utils/workflows';
import styles from './FlowHistoryPage.module.scss';

const PAGE = 20;
const MOST = 200;

/** How a workflow changed, what starts it, and what it did. */
export default function FlowHistoryPage() {
  const [address] = useSearchParams();
  const id = address.get('id') ?? '';
  const { currentData, error, refetch } = useGetWorkflowQuery(id, {
    skip: !id,
    refetchOnMountOrArgChange: true,
  });
  if (currentData) return <Story key={id} workflow={currentData} />;
  if (id && !error) return <ListSkeleton label="Loading the history…" />;
  return (
    <NotLoaded
      title="This workflow is not here"
      error={
        error ?? {
          kind: 'refused',
          title: 'No workflow is chosen.',
          message: 'Choose one on the screen “Workflows”.',
          fields: [],
          runId: null,
        }
      }
      onRetry={refetch}
    />
  );
}

function Story({ workflow }: { workflow: Workflow }) {
  const { id, title, version } = workflow;
  const [address, setAddress] = useSearchParams();
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data: flows } = useGetWorkflowsQuery();
  const flow = flows?.find((item) => item.id === id);
  const [isStarting, setIsStarting] = useState(false);
  const run = address.get('run');
  const showRun = (runId: string | null) =>
    setAddress(runId ? { id, run: runId } : { id }, { replace: runId === null });
  return (
    <div className={styles.page}>
      <header className={styles.top}>
        <div>
          <h2>{title}</h2>
          <p>How this routine changed, what starts it, and what it did.</p>
        </div>
        <Button
          icon="play"
          disabled={isOffline || !flow?.is_tested || Boolean(flow.problem)}
          onClick={() => setIsStarting(true)}
        >
          Run now
        </Button>
        <Link to={`/workflows/edit?id=${id}`}>
          <Icon name="workflow" /> Open builder
        </Link>
      </header>
      {isOffline && (
        <ListNotice icon="wifi-off">This may be out of date. Lumi tries again.</ListNotice>
      )}
      {flow && !flow.is_tested && (
        <ListNotice icon="eye">
          Version {version} was not simulated yet. Simulate it in the builder. After that it can
          run.
        </ListNotice>
      )}
      <div className={styles.columns}>
        <Versions workflow={workflow} canSave={!isOffline} />
        <Starters workflow={workflow} nextAt={flow?.next_at ?? null} canSave={!isOffline} />
      </div>
      <Runs id={id} onOpen={showRun} />
      {isStarting && (
        <StartFlow
          workflow={workflow}
          isDry={false}
          onStarted={({ id: runId }) => {
            setIsStarting(false);
            showRun(runId);
          }}
          onClose={() => setIsStarting(false)}
        />
      )}
      {run && (
        <Dialog title="Run" size="side" onClose={() => showRun(null)}>
          <FlowRunView key={run} id={run} />
        </Dialog>
      )}
    </div>
  );
}

const labelOf = ({ number, remark }: Version, current: number) =>
  `v${number}${remark ? ` ${remark}` : ''}${number === current ? ' (current)' : ''}`;

function Versions({ workflow, canSave }: { workflow: Workflow; canSave: boolean }) {
  const { id, version: current } = workflow;
  const now = useNow();
  const { data: versions = [] } = useGetVersionsQuery({ id, everySave: true });
  const [chosen, setChosen] = useState<{ one?: number; two?: number }>({});
  const one = chosen.one ?? Math.max(1, current - 1);
  const two = chosen.two ?? current;
  const { currentData: items, error } = useCompareFlowsQuery(
    { id, one, two },
    { skip: one === two },
  );
  const [restoreVersion, { isLoading }] = useRestoreVersionMutation();
  const toast = useToast();
  const options = versions.map((version) => ({
    value: String(version.number),
    label: labelOf(version, current),
  }));

  async function restore() {
    const saveId = crypto.randomUUID();
    const result = await saveWithRetry(() =>
      restoreVersion({ id, number: one, saveId, baseVersion: current }),
    );
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not restored. ${result.failure.title}` });
      return;
    }
    toast({ text: `Version ${one} is back, as version ${result.data.version}` });
    setChosen({});
  }

  return (
    <section className={styles.card} aria-labelledby="versions">
      <h2 id="versions">Versions</h2>
      <ol className={styles.versions}>
        {versions.map((version) => (
          <li key={version.number}>
            <button
              type="button"
              aria-current={version.number === one || undefined}
              onClick={() => setChosen({ one: version.number, two: current })}
            >
              <strong>{labelOf(version, current)}</strong>
              <span>
                {version.author === 'user' ? 'You' : 'Lumi'} · {whenOf(version.saved_at, now)}
              </span>
            </button>
          </li>
        ))}
      </ol>
      <div className={styles.compare}>
        <Select
          aria-label="Older version"
          value={one}
          options={options}
          onChange={({ target }) => setChosen({ one: Number(target.value), two })}
        />
        <span aria-hidden="true">→</span>
        <Select
          aria-label="Newer version"
          value={two}
          options={options}
          onChange={({ target }) => setChosen({ one, two: Number(target.value) })}
        />
        <Button
          variant="secondary"
          icon="rotate-ccw"
          disabled={!canSave || one === current}
          loading={isLoading}
          onClick={() => void restore()}
        >
          Restore v{one}
        </Button>
      </div>
      <p role="status">
        {error
          ? toFailure(error).message
          : one === two
            ? 'Choose two versions to compare.'
            : items?.length === 0
              ? 'These versions do the same.'
              : ''}
      </p>
      {one !== two && items && (
        <ul className={styles.changes} aria-label="Differences">
          {items.map((item, index) => (
            <Change key={index} item={item} />
          ))}
        </ul>
      )}
    </section>
  );
}

const CHANGES: Record<Difference['change'], string> = {
  added: 'new',
  removed: 'removed',
  changed: 'changed',
  moved: 'moved',
};

function Change({ item: { change, title, before, after } }: { item: Difference }) {
  return (
    <li>
      <strong>
        {title} <span>· {CHANGES[change]}</span>
      </strong>
      {before && (
        <p className={styles.removed}>
          <span aria-hidden="true">− </span>
          <span className="visually-hidden">Before: </span>
          {before}
        </p>
      )}
      {after && (
        <p className={styles.added}>
          <span aria-hidden="true">+ </span>
          <span className="visually-hidden">After: </span>
          {after}
        </p>
      )}
    </li>
  );
}

interface StartersProps {
  workflow: Workflow;
  nextAt: string | null;
  canSave: boolean;
}

/** What starts the workflow. Each can be switched off without opening the builder. */
function Starters({ workflow, nextAt, canSave }: StartersProps) {
  const { data } = useCheckWorkflowQuery(workflow);
  const [updateRecord, { isLoading }] = useUpdateRecordMutation();
  const toast = useToast();
  const { id, version, triggers } = workflow;

  async function change(triggerId: string, isOn: boolean) {
    const save = {
      id,
      saveId: crypto.randomUUID(),
      baseVersion: version,
      changes: {
        triggers: triggers.map((one) => (one.id === triggerId ? { ...one, is_on: isOn } : one)),
      },
      remark: isOn ? 'Trigger switched on' : 'Trigger switched off',
    };
    const result = await saveWithRetry(() => updateRecord(save));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  return (
    <section className={styles.card} aria-labelledby="starters">
      <h2 id="starters">What starts it</h2>
      {triggers.length === 0 && <p>Only you, by hand. Add a trigger in the builder.</p>}
      <ul className={styles.starters}>
        {triggers.map((trigger) => {
          const { label, icon } = TRIGGER_KINDS[trigger.kind];
          const text = data?.triggers.find((item) => item.id === trigger.id)?.text ?? label;
          return (
            <li key={trigger.id}>
              <Icon name={icon} />
              <span>{text}</span>
              <label>
                <input
                  type="checkbox"
                  role="switch"
                  aria-label={`${text} is on`}
                  checked={trigger.is_on}
                  disabled={!canSave || isLoading}
                  onChange={({ target }) => void change(trigger.id, target.checked)}
                />
                {trigger.is_on ? 'On' : 'Off'}
              </label>
            </li>
          );
        })}
      </ul>
      {nextAt && <p>Next time: {whenOf(nextAt)}</p>}
    </section>
  );
}

/** In a few words, how a run went. */
function detailOf({ problem, undone, left, usd }: FlowRun): string {
  const parts = [
    problem,
    undone.length > 0 && `${undone.length} taken back`,
    left.length > 0 && `${left.length} could not be taken back`,
    showUsd(usd),
  ];
  return parts.filter(Boolean).join(' · ');
}

function Runs({ id, onOpen }: { id: string; onOpen: (run: string) => void }) {
  const [limit, setLimit] = useState(PAGE);
  const now = useNow();
  const { data, error, isFetching, refetch } = useGetFlowRunsQuery(
    { workflow_id: id, limit },
    { refetchOnMountOrArgChange: true },
  );
  return (
    <section className={styles.card} aria-labelledby="runs">
      <h2 id="runs">Run history</h2>
      {!data && error && (
        <NotLoaded title="Could not load the runs" error={error} onRetry={refetch} />
      )}
      {data?.runs.length === 0 && <p>It has not run yet.</p>}
      {data && data.runs.length > 0 && (
        <div className={styles.table}>
          <table>
            <caption className="visually-hidden">Runs, the newest first</caption>
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Version</th>
                <th scope="col">Result</th>
                <th scope="col">Detail</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((run) => {
                const [tone, label] = FLOW_STATUS[run.status];
                return (
                  <tr key={run.id}>
                    <th scope="row">
                      <button type="button" onClick={() => onOpen(run.id)}>
                        {whenOf(run.created_at, now)}
                      </button>
                    </th>
                    <td>
                      v{run.version} · {startedBy(run)}
                    </td>
                    <td>
                      <Pill tone={run.is_dry && run.status === 'done' ? 'dry' : tone} dot>
                        {label}
                      </Pill>
                    </td>
                    <td>{detailOf(run)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {data?.has_more && limit < MOST && (
        <Button variant="ghost" loading={isFetching} onClick={() => setLimit(MOST)}>
          Show more
        </Button>
      )}
    </section>
  );
}
