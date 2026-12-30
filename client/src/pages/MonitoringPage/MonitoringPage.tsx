import { useId, useState, type SyntheticEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useUpdateSettingsMutation } from '@/api/lumiApi';
import { useFindRunQuery, useGetActivityQuery, useGetCostsQuery } from '@/api/monitoringApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import notFound from '@/assets/illustrations/ill-empty-search.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { useNameOf } from '@/components/organisms/ChatThread/RoutePanel';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import type { CostReport, FoundRun } from '@/types/monitoring';
import { localZone } from '@/utils/dates';
import { exactUsd, showCount, showSeconds } from '@/utils/money';
import { inTen, overspend, showRange, sliderTop, usd } from '@/utils/monitoring';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { CostChart } from './CostChart';
import { MonitoringTabs } from './MonitoringTabs';
import styles from './Monitoring.module.scss';

const FRESH = { refetchOnMountOrArgChange: true };

/** What the month will probably cost, what another budget would mean, and any run by its id. */
export default function MonitoringPage() {
  const { data, error, isLoading, refetch } = useGetCostsQuery(localZone(), FRESH);
  const showSkeleton = useSkeleton(isLoading);

  if (showSkeleton) return <ListSkeleton label="Loading the forecast…" />;
  return (
    <div className={styles.page}>
      <MonitoringTabs />
      {data && error && (
        <ListNotice icon="wifi-off">These numbers may be out of date. Lumi tries again.</ListNotice>
      )}
      {data && <Costs report={data} />}
      {!data && error && (
        <NotLoaded title="Could not load the forecast" error={error} onRetry={refetch} />
      )}
      {!isLoading && <Runs />}
    </div>
  );
}

// Costs

function Costs({ report }: { report: CostReport }) {
  const { so_far: soFar, based_on: days, end, budget, quarter } = report;
  const over = overspend(report);
  const outlook = !budget
    ? ['–', 'Choose a budget below']
    : soFar > budget
      ? [usd(soFar - budget), 'more than your budget already']
      : !end
        ? ['–', 'It needs a forecast first']
        : over
          ? [
              usd(over.usd),
              over.early
                ? `reached about ${over.early} ${over.early === 1 ? 'day' : 'days'} early`
                : 'on the last day',
            ]
          : ['None', 'You will probably stay within it'];
  const tiles: [string, string, string][] = [
    ['This month so far', usd(soFar), `${days} whole ${days === 1 ? 'day' : 'days'} of data`],
    [
      'Forecast for the month',
      end ? `about ${usd(end.middle)}` : 'Not yet',
      end ? `probably ${showRange(end)}` : 'It needs 5 whole days of data',
    ],
    ['Budget', budget ? usd(budget) : 'None', budget ? 'set by you' : 'nothing is set'],
    ['Likely overspend', outlook[0] ?? '', outlook[1] ?? ''],
  ];
  return (
    <>
      <dl className={styles.tiles}>
        {tiles.map(([name, value, detail]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <strong>{value}</strong>
              <span>{detail}</span>
            </dd>
          </div>
        ))}
      </dl>
      <div className={styles.columns}>
        <CostChart report={report} />
        <div className={styles.stack}>
          <WhatIf key={budget} report={report} />
          <section className={styles.card}>
            <h2>What the forecast does not know</h2>
            <p>
              {end
                ? `It is a range, not a promise. It mixes your last ${days} whole days in 2,000 ways, and 8 of 10 results lie in the range. It gets better with more days.`
                : `With ${days} whole ${days === 1 ? 'day' : 'days'}, any number would be a guess, so Lumi shows none.`}{' '}
              A new model, a new price or a new habit is not in it.
            </p>
            {quarter && <p>The next 90 days, if you go on like this: {showRange(quarter)}.</p>}
            <p>
              <Link to="/usage">Usage &amp; cost</Link> shows where the money went.
            </p>
          </section>
        </div>
      </div>
    </>
  );
}

/** How likely another budget would be enough. Nothing is asked from the backend for it. */
function WhatIf({ report }: { report: CostReport }) {
  const max = sliderTop(report);
  const [value, setValue] = useState(report.budget || Math.ceil(max / 2));
  const [updateSettings, { isLoading }] = useUpdateSettingsMutation();
  const toast = useToast();
  const id = useId();
  const isSet = value === report.budget;

  async function save() {
    const result = await saveWithRetry(() => updateSettings({ monthly_budget_usd: value }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
    else toast({ text: `Your budget is now ${usd(value)} a month` });
  }

  return (
    <section className={styles.card}>
      <div className={styles.row}>
        <label htmlFor={id}>What if my budget were…</label>
        <output htmlFor={id}>{usd(value)}</output>
      </div>
      <input
        id={id}
        type="range"
        min={1}
        max={max}
        value={value}
        aria-valuetext={usd(value)}
        onChange={(event) => setValue(Number(event.target.value))}
      />
      <p role="status">
        {report.totals.length > 0
          ? `At ${usd(value)}, you would stay within the budget in ${inTen(report.totals, value)} likely outcomes.`
          : 'Lumi can say how likely it is as soon as there are 5 whole days of data.'}
      </p>
      <Button variant="secondary" loading={isLoading} disabled={isSet} onClick={() => void save()}>
        {isSet ? 'This is your budget' : `Make ${usd(value)} my budget`}
      </Button>
      <p>A budget only warns you. It never stops Lumi.</p>
    </section>
  );
}

// Runs

function Runs() {
  const [address, setAddress] = useSearchParams();
  const id = address.get('run') ?? '';
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const now = useNow();
  const { data, error, refetch } = useGetActivityQuery(
    { offset: (page - 1) * size, limit: size },
    FRESH,
  );
  const nameOf = useNameOf();
  const fieldId = useId();

  function open(run: string) {
    setAddress(run ? { run } : {}, { preventScrollReset: true });
  }
  function lookUp(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    open(String(new FormData(event.currentTarget).get('run')).trim());
  }

  return (
    <section className={styles.section} aria-labelledby="runs">
      <h2 id="runs">Find a run by its id</h2>
      <form className={styles.find} onSubmit={lookUp}>
        <label htmlFor={fieldId}>Id of the run</label>
        <TextInput
          key={id}
          id={fieldId}
          name="run"
          defaultValue={id}
          maxLength={100}
          placeholder="It stands in error messages and in the log"
          autoComplete="off"
          spellCheck={false}
        />
        <Button type="submit" icon="search">
          Look up
        </Button>
      </form>
      {id && <Found key={id} id={id} onClose={() => open('')} />}
      <h2>The last runs</h2>
      {!data && error && (
        <NotLoaded title="Could not load the runs" error={error} onRetry={refetch} />
      )}
      {data?.total === 0 && (
        <ListState image={emptyList} title="No runs yet">
          Ask something in the <Link to="/chat">chat</Link>, and it appears here with its time and
          cost.
        </ListState>
      )}
      {data && data.total > 0 && (
        <>
          <div className={styles.table} role="region" aria-label="The last runs" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">What</th>
                  <th scope="col">When</th>
                  <th scope="col">Time</th>
                  <th scope="col">Cost</th>
                  <th scope="col">
                    <span className="visually-hidden">Details</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((run) => (
                  <tr key={run.id} data-open={run.id === id || undefined}>
                    <th scope="row">
                      {run.what} {run.is_failed && <Pill tone="error">failed</Pill>}
                      {run.assistant && (
                        <small>
                          {run.assistant === 'own assistant'
                            ? 'An own assistant'
                            : nameOf(run.assistant)}
                        </small>
                      )}
                    </th>
                    <td>{whenOf(run.started_at, now)}</td>
                    <td data-label="Time">{showSeconds(run.ms)}</td>
                    <td data-label="Cost">{exactUsd(run.usd)}</td>
                    <td>
                      <Button
                        variant="ghost"
                        aria-label={`Show ${run.what}, ${whenOf(run.started_at, now)}`}
                        onClick={() => {
                          open(run.id);
                          document.getElementById('runs')?.scrollIntoView();
                        }}
                      >
                        Show
                      </Button>
                    </td>
                  </tr>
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
    </section>
  );
}

function Found({ id, onClose }: { id: string; onClose: () => void }) {
  const { data, error, isFetching } = useFindRunQuery(id);
  if (isFetching && !data) return <ListSkeleton label="Looking for the run…" rows={2} />;
  if (error) {
    const { title, message } = toFailure(error);
    return (
      <ListState isProblem image={notFound} title={title}>
        {message}
      </ListState>
    );
  }
  return data ? <RunCard run={data} onClose={onClose} /> : null;
}

const OK = ['ok', 'done'];

function RunCard({ run, onClose }: { run: FoundRun; onClose: () => void }) {
  const count = `${showCount(run.steps.length)} ${run.steps.length === 1 ? 'step' : 'steps'}`;
  const time = run.ms === null ? 'still running' : showSeconds(run.ms);
  return (
    <section className={styles.card} aria-label="The run you looked for">
      <div className={styles.row}>
        <h3>{run.what}</h3>
        <Pill tone={OK.includes(run.status) ? 'success' : 'neutral'} dot>
          {run.status}
        </Pill>
        <Button variant="ghost" icon="x" aria-label="Close this run" onClick={onClose} />
      </div>
      <p role="status">
        {[whenOf(run.started_at), count, time, exactUsd(run.usd)].join(' · ')}
        {run.hidden > 0 &&
          ` · ${showCount(run.hidden)} private ${run.hidden === 1 ? 'text' : 'texts'} hidden`}
      </p>
      <p className={styles.id}>{run.id}</p>
      <ol className={styles.steps} aria-label="Steps" tabIndex={0}>
        {run.steps.map((step, index) => (
          <li key={index} style={{ paddingLeft: `${8 + 16 * Math.min(step.depth, 5)}px` }}>
            <strong>{step.name}</strong>{' '}
            {!OK.includes(step.status) && <Pill tone="warning">{step.status}</Pill>}
            <span>
              {step.ms !== null && `${showCount(step.ms)} ms`}
              {step.usd !== null && Number(step.usd) > 0 && ` · ${exactUsd(step.usd)}`}
            </span>
            {Object.keys(step.details).length > 0 && (
              <small>
                {Object.entries(step.details)
                  .map(([name, value]) => `${name}: ${value}`)
                  .join(' · ')}
              </small>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
