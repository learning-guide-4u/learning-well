import { useState } from 'react';
import {
  useClearCrashesMutation,
  useGetHealthReportQuery,
  useGetTestsQuery,
  useStartTestMutation,
  useStopTestMutation,
} from '@/api/monitoringApi';
import { useGetSettingsQuery, useUpdateSettingsMutation } from '@/api/lumiApi';
import { useGetExtensionsQuery } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { MonitoringTabs } from '@/pages/MonitoringPage/MonitoringTabs';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { CategoryScore, HealthReport, QualityTest, TestList } from '@/types/monitoring';
import { exactUsd, showCount } from '@/utils/money';
import { VERDICTS } from '@/utils/monitoring';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { CasesCard } from './CasesCard';
import { AnswersDialog, StartDialog, type Wanted } from './TestDialogs';
import styles from './Checks.module.scss';

const FRESH = { refetchOnMountOrArgChange: true };
const NAMES = { test: 'Test', compare: 'Comparison', judge: 'Test of the judge' };
const TONES = { good: 'success', note: 'warning', problem: 'error' } as const;
const STATES = { good: 'Good', note: 'Worth a look', problem: 'Problem' };

const isBusy = ({ status }: QualityTest) => status === 'waiting' || status === 'running';

/** How good the answers are, whether a new wording is really better, and how Lumi itself is. */
export default function ChecksPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const tests = useGetTestsQuery({ offset: 0, limit: 20 }, FRESH);
  const health = useGetHealthReportQuery(undefined, FRESH);
  const showSkeleton = useSkeleton(tests.isLoading);
  const [wanted, setWanted] = useState<Wanted | null>(null);
  const [opened, setOpened] = useState<QualityTest | null>(null);
  const error = tests.error ?? health.error;

  if (showSkeleton) return <ListSkeleton label="Loading scores and health…" />;
  if (!tests.data) {
    return error ? (
      <NotLoaded
        title="Could not load this page"
        error={error}
        onRetry={() => Promise.all([tests.refetch(), health.refetch()])}
      />
    ) : null;
  }
  const { items } = tests.data;
  const busy = items.find(isBusy);
  const canStart = !isOffline && !busy;
  return (
    <div className={styles.page}>
      <MonitoringTabs />
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This page may be out of date. Lumi tries again.</ListNotice>
      )}
      {busy && <Progress test={busy} />}
      <div className={styles.columns}>
        <Scores list={tests.data} canStart={canStart} onStart={setWanted} onOpen={setOpened} />
        <Comparison items={items} canStart={canStart} onStart={setWanted} onOpen={setOpened} />
        <Judge list={tests.data} canStart={canStart} />
        <CasesCard canChange={!isOffline} />
        <Health report={health.data} />
        {health.data && <Crashes report={health.data} canChange={!isOffline} />}
      </div>
      {items.length > 0 && <History items={items} onOpen={setOpened} />}
      {wanted && <StartDialog wanted={wanted} onClose={() => setWanted(null)} />}
      {opened && <AnswersDialog test={opened} onClose={() => setOpened(null)} />}
    </div>
  );
}

interface CardProps {
  canStart: boolean;
  onStart: (wanted: Wanted) => void;
  onOpen: (test: QualityTest) => void;
}

function Progress({ test }: { test: QualityTest }) {
  const [stop, { isLoading }] = useStopTestMutation();
  return (
    <div className={styles.progress} role="status">
      <p>
        <strong>{NAMES[test.kind]} is running.</strong> {showCount(test.answered)} answers so far ·{' '}
        {exactUsd(test.usd)} · You can leave this screen.
      </p>
      <Button
        variant="secondary"
        icon="square"
        loading={isLoading}
        onClick={() => void stop(test.id)}
      >
        Stop
      </Button>
    </div>
  );
}

// Scores

function Scores({ list, canStart, onStart, onOpen }: CardProps & { list: TestList }) {
  const nameOf = useAssistantName();
  const last = list.items.find((test) => test.kind === 'test' && test.result.whole);
  const { drift } = list;
  return (
    <section className={styles.card} aria-labelledby="scores">
      <div className={styles.row}>
        <h2 id="scores">How good the answers are</h2>
        <Button
          variant="secondary"
          icon="play"
          disabled={!canStart}
          onClick={() => onStart({ kind: 'test' })}
        >
          Test
        </Button>
      </div>
      {last?.result.whole ? (
        <>
          <p>
            {nameOf(last.assistant)} · {whenOf(last.created_at)} · {last.model}
            {last.status !== 'done' && ' · ended early, so this is only a part'}
          </p>
          <ScoreRows parts={[...last.result.categories, last.result.whole]} />
          <p>
            The dot is the score, from 0 to 1. The bar shows where the true score probably lies. A
            wide bar means: too few questions to be sure.
          </p>
          {drift && (
            <p>
              <strong>Since the test before:</strong> {drift.says}
              {!drift.same_model && ' The two tests used different models.'}
            </p>
          )}
          <Button variant="ghost" onClick={() => onOpen(last)}>
            See each answer
          </Button>
        </>
      ) : (
        <p>
          Lumi asks its assistants questions with known answers, in an invented calendar and with
          invented documents. Your own data is not touched. Nothing has been tested yet.
        </p>
      )}
    </section>
  );
}

/** A dot for each score, and a bar for the range around it. */
function ScoreRows({ parts }: { parts: CategoryScore[] }) {
  return (
    <ul className={styles.scores}>
      {parts.map(({ category, name, cases, new: score }) => (
        <li key={category}>
          <span>
            {name}
            <small>
              {cases} {cases === 1 ? 'question' : 'questions'}
            </small>
          </span>
          <Track {...score} />
          <span>
            <strong>{score.middle.toFixed(2)}</strong>
            <small>
              {score.low.toFixed(2)} to {score.high.toFixed(2)}
            </small>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Track({ low, middle, high }: { low: number; middle: number; high: number }) {
  return (
    <span className={styles.track} aria-hidden="true">
      <span style={{ left: `${100 * low}%`, width: `${100 * (high - low)}%` }} />
      <i style={{ left: `${100 * middle}%` }} />
    </span>
  );
}

// Comparing two wordings

function Comparison({ items, canStart, onStart, onOpen }: CardProps & { items: QualityTest[] }) {
  const nameOf = useAssistantName();
  const last = items.find((test) => test.kind === 'compare' && test.result.whole?.old);
  const whole = last?.result.whole;
  const [tone, verdict] = VERDICTS[whole?.verdict ?? 'unsure'];
  return (
    <section className={styles.card} aria-labelledby="comparison">
      <div className={styles.row}>
        <h2 id="comparison">Is a new wording better?</h2>
        <Button
          variant="secondary"
          icon="play"
          disabled={!canStart}
          onClick={() => onStart({ kind: 'compare' })}
        >
          Compare
        </Button>
      </div>
      {last && whole?.old ? (
        <>
          <p>
            {nameOf(last.assistant)} · {whenOf(last.created_at)} · {whole.cases} questions, each
            asked {last.repeats} {last.repeats === 1 ? 'time' : 'times'}
            {last.status !== 'done' && ' · ended early, so this is only a part'}
          </p>
          <ScoreRows
            parts={[
              { ...whole, category: 'old', name: 'Wording of now', new: whole.old },
              { ...whole, category: 'new', name: 'Proposed wording' },
            ]}
          />
          <div className={styles.verdict}>
            <Pill tone={last.result.is_passed ? tone : tone === 'success' ? 'warning' : tone}>
              {last.result.is_passed === false && verdict === 'Better' ? 'Mixed' : verdict}
            </Pill>
            <p>{last.result.says}</p>
          </div>
          {whole.difference && (
            <p>
              The difference is {showSigned(whole.difference.middle)}. It can be anything from{' '}
              {showSigned(whole.difference.low)} to {showSigned(whole.difference.high)}.
            </p>
          )}
          <Button variant="ghost" onClick={() => onOpen(last)}>
            See each answer
          </Button>
        </>
      ) : (
        <p>
          Write other instructions for an assistant, and Lumi asks both versions the same questions.
          It calls the new one better only if the difference is larger than chance. Nothing is
          changed by a comparison.
        </p>
      )}
    </section>
  );
}

const showSigned = (value: number) => `${value > 0 ? '+' : ''}${value.toFixed(2)}`;

// The judge

function Judge({ list: { judge }, canStart }: { list: TestList; canStart: boolean }) {
  const [start, { isLoading }] = useStartTestMutation();
  const toast = useToast();

  async function test() {
    const order = { save_id: crypto.randomUUID(), kind: 'judge' } as const;
    const result = await saveWithRetry(() => start(order));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not started. ${result.failure.message}` });
    }
  }

  return (
    <section className={styles.card} aria-labelledby="judge">
      <div className={styles.row}>
        <h2 id="judge">Can the judge be trusted?</h2>
        <Button
          variant="secondary"
          icon="play"
          loading={isLoading}
          disabled={!canStart}
          onClick={() => void test()}
        >
          Test the judge
        </Button>
      </div>
      <p>
        A language model gives the grades, and it can be wrong too. So it also grades answers whose
        right grade is fixed, and comes with Lumi.
      </p>
      {judge ? (
        <>
          <Pill tone={judge.is_trusted ? 'success' : 'warning'} dot>
            {judge.is_trusted ? 'It agrees with the fixed grades' : 'Do not rely on its grades'}
          </Pill>
          <p>
            It graded {judge.answers} such answers, each several times.{' '}
            {Math.round(100 * judge.close)} % of its grades were at most one step away from the
            fixed ones. {judge.swapped} of its grades called a bad answer good, or a good one bad.
            Asked again, its grade moves by {judge.spread.toFixed(2)} steps on average.
          </p>
          <p>
            {judge.model} · {whenOf(judge.tested_at)}
          </p>
        </>
      ) : (
        <p>It has not been tested yet with your model.</p>
      )}
    </section>
  );
}

// Health and crash reports

/** The check reads some files, so it can come later than the rest. */
function Health({ report }: { report?: HealthReport }) {
  return (
    <section className={styles.card} aria-labelledby="health">
      <div className={styles.row}>
        <h2 id="health">Health and recovery</h2>
        {report && <span>Lumi {report.version}</span>}
      </div>
      {!report && <p role="status">Lumi is looking at itself…</p>}
      <ul className={styles.health}>
        {report?.items.map(({ key, name, state, says }) => (
          <li key={key}>
            <span>
              <strong>{name}</strong>
              <Pill tone={TONES[state]} dot>
                {STATES[state]}
              </Pill>
            </span>
            <p>{says}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Crashes({ report, canChange }: { report: HealthReport; canChange: boolean }) {
  const { data: settings } = useGetSettingsQuery();
  const [updateSettings, { isLoading }] = useUpdateSettingsMutation();
  const [clear, { isLoading: isClearing }] = useClearCrashesMutation();
  const toast = useToast();
  const setting = settings?.find(({ name }) => name === 'share_crash_reports');
  const { reports, is_shared: isShared, has_address: hasAddress } = report;

  async function change(value: boolean) {
    const result = await saveWithRetry(() => updateSettings({ share_crash_reports: value }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }
  async function remove() {
    const { error } = await clear();
    if (error) toast({ tone: 'error', text: `Not deleted. ${toFailure(error).title}` });
  }

  return (
    <section className={styles.card} aria-labelledby="crashes">
      <div className={styles.row}>
        <h2 id="crashes">Crash reports</h2>
        <Pill tone={isShared && hasAddress ? 'warning' : 'success'} dot>
          {isShared && hasAddress ? 'On · reports are sent' : 'Nothing is sent'}
        </Pill>
      </div>
      <label className={styles.switch}>
        <input
          type="checkbox"
          role="switch"
          checked={isShared}
          disabled={!canChange || !setting || setting.locked || isLoading}
          onChange={(event) => void change(event.target.checked)}
        />
        Allow Lumi to send crash reports
      </label>
      {isShared && !hasAddress && (
        <p role="status">
          You said yes, but no address is set, so the reports still stay on this computer.
        </p>
      )}
      <p>A report contains only:</p>
      <ul className={styles.list}>
        <li>the kind of error, and the places in Lumi’s own code</li>
        <li>the versions of Lumi, Python and your system</li>
        <li>when it happened, and how often</li>
      </ul>
      <p>Never your chats, file names, or the text of an error message.</p>
      {reports.length === 0 ? (
        <p>There are no reports. Lumi has not had an unexpected error.</p>
      ) : (
        <details>
          <summary>
            See the {reports.length === 1 ? 'report' : `${reports.length} reports`} on this computer
          </summary>
          <pre tabIndex={0} aria-label="Crash reports, word for word">
            {JSON.stringify(reports, null, 2)}
          </pre>
          <Button
            variant="ghost"
            icon="trash-2"
            loading={isClearing}
            disabled={!canChange}
            onClick={() => void remove()}
          >
            Delete all reports
          </Button>
        </details>
      )}
    </section>
  );
}

// Earlier tests

function History({ items, onOpen }: { items: QualityTest[]; onOpen: (test: QualityTest) => void }) {
  const nameOf = useAssistantName();
  return (
    <section className={styles.history} aria-labelledby="history">
      <h2 id="history">The last tests</h2>
      <ul>
        {items.map((test) => (
          <li key={test.id}>
            <span>
              <strong>{NAMES[test.kind]}</strong>
              {test.kind !== 'judge' && ` · ${nameOf(test.assistant)}`}
              <small>
                {whenOf(test.created_at)} · {test.model} · {showCount(test.answered)} answers ·{' '}
                {exactUsd(test.usd)}
              </small>
              <small>{test.problem || (test.kind !== 'judge' && test.result.says)}</small>
            </span>
            {test.status !== 'done' && (
              <Pill tone={test.status === 'failed' ? 'error' : 'neutral'}>{test.status}</Pill>
            )}
            <Button
              variant="ghost"
              aria-label={`Open the ${NAMES[test.kind].toLowerCase()} of ${whenOf(test.created_at)}`}
              onClick={() => onOpen(test)}
            >
              Open
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function useAssistantName() {
  const { data } = useGetExtensionsQuery();
  return (assistant: string) =>
    assistant ? (data?.names[assistant] ?? 'An assistant that was deleted') : 'All assistants';
}
