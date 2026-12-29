import { Link } from 'react-router';
import { useChangeRunMutation, useCompareRunsQuery } from '@/api/runsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Comparison, Line, Run, Step } from '@/types/runs';
import { modelName, showSeconds, showUsd } from '@/utils/money';
import { isActive, linkToResult, STEP_STATUS } from '@/utils/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './RunsPage.module.scss';

const RESULTS: Record<Comparison['steps'][number]['result'], [Tone, string]> = {
  same: ['neutral', 'Same'],
  changed: ['warning', 'Changed'],
  new: ['success', 'New'],
  missing: ['error', 'Missing'],
};

/** Two runs of the same assistant, with the lines marked that are not in both. */
export function CompareRuns({ one, two }: { one: string; two: string }) {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useCompareRunsQuery(
    { one, two },
    { refetchOnMountOrArgChange: true },
  );
  const showSkeleton = useSkeleton(isLoading);
  const [changeRun, { isLoading: isKeeping }] = useChangeRunMutation();
  const toast = useToast();
  if (showSkeleton) return <ListSkeleton label="Comparing the runs…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not compare these runs" error={error} onRetry={refetch} />
    ) : null;
  }

  async function keep(run: Run) {
    const result = await saveWithRetry(() => changeRun({ id: run.id, what: 'keep' }));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not possible. ${result.failure.message}` });
    } else toast({ text: 'This is the main result now' });
  }

  const { steps } = data;
  const sum = (side: 'one' | 'two', what: (step: Step) => number) =>
    steps.reduce((total, pair) => total + (pair[side] ? what(pair[side]) : 0), 0);
  const time = (side: 'one' | 'two') => showSeconds(sum(side, ({ ms }) => ms));
  const cost = (side: 'one' | 'two') => showUsd(String(sum(side, ({ usd }) => Number(usd))));
  const differences = [
    data.changed && `${data.changed} changed`,
    data.new && `${data.new} new`,
    data.gone && `${data.gone} gone`,
  ].filter(Boolean);
  const isCopied = steps.some(({ two: step }) => step?.is_copied);
  const other = data.two.is_main ? data.one : data.two;

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <Link to={`/runs?id=${two}`}>
          <Icon name="arrow-left" /> Back to the run
        </Link>
        <h2>{data.one.title}</h2>
      </div>
      <div className={styles.pair}>
        <Side run={data.one} lines={data.first} steps={steps.map((pair) => pair.one)} />
        <Side run={data.two} lines={data.second} steps={steps.map((pair) => pair.two)} />
      </div>
      <div className={styles.numbers}>
        <dl>
          <div>
            <dt>Time</dt>
            <dd>
              {time('one')} → {time('two')}
            </dd>
          </div>
          <div>
            <dt>Cost</dt>
            <dd>
              {cost('one')} → {cost('two')}
            </dd>
          </div>
          <div>
            <dt>Differences</dt>
            <dd>{differences.join(', ') || 'None'}</dd>
          </div>
        </dl>
        {!data.one.is_main !== !data.two.is_main && !isActive(other) && (
          <Button
            icon="check"
            disabled={isOffline}
            loading={isKeeping}
            onClick={() => void keep(other)}
          >
            {`Keep the ${other === data.one ? 'left' : 'right'} one as the main result`}
          </Button>
        )}
      </div>
      {isCopied && (
        <p>Steps that were taken over from the first run took no time and cost nothing.</p>
      )}
      <div className={styles.table} role="region" aria-label="Steps side by side" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Left</th>
              <th scope="col">Right</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {steps.map((pair, index) => {
              const [tone, label] = RESULTS[pair.result];
              return (
                // Two steps can have the same title, and the list never changes its order.
                <tr key={index}>
                  <th scope="row">{pair.title}</th>
                  <td data-label="Left">{showStep(pair.one)}</td>
                  <td data-label="Right">{showStep(pair.two)}</td>
                  <td>
                    <Pill tone={tone} dot>
                      {label}
                    </Pill>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function showStep(step: Step | null): string {
  if (!step) return '–';
  if (step.is_copied) return 'taken over';
  return step.status === 'done' ? showSeconds(step.ms) : STEP_STATUS[step.status][1].toLowerCase();
}

interface SideProps {
  run: Run;
  lines: Line[];
  steps: (Step | null)[];
}

function Side({ run, lines, steps }: SideProps) {
  const models = [
    ...new Set(steps.flatMap((step) => (step?.model ? [modelName(step.model)] : []))),
  ];
  const name = `${run.parent_id ? 'Replay' : 'First run'}${run.is_main ? ' · main result' : ''}`;
  return (
    <section className={styles.card} aria-label={name}>
      <h3>{name}</h3>
      <p>
        {[...models, whenOf(run.created_at)].join(' · ')}
        {run.settings.wish && ` · “${run.settings.wish}”`}
      </p>
      {lines.length === 0 ? (
        <p>Nothing came out.</p>
      ) : (
        <ul className={styles.lines}>
          {lines.map(({ text, is_different: isDifferent }, index) => (
            <li key={index} data-different={isDifferent || undefined}>
              {isDifferent && <span className="visually-hidden">Different: </span>}
              {text}
            </li>
          ))}
        </ul>
      )}
      <Link to={linkToResult(run)}>Open this result</Link>
    </section>
  );
}
