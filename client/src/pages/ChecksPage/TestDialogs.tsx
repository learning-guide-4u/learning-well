import { useState, type SyntheticEvent } from 'react';
import {
  useGetExpectedQuery,
  useGetTestQuery,
  useRemoveTestMutation,
  useStartTestMutation,
} from '@/api/monitoringApi';
import { useGetExtensionsQuery } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Failure } from '@/types/failure';
import type { QualityTest, TestAnswer } from '@/types/monitoring';
import { showUsd } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import styles from './Checks.module.scss';

export interface Wanted {
  kind: 'test' | 'compare';
}

const REPEATS = ['1', '3', '5', '10'];

/** Says what a test costs before it starts, and asks for the most it may cost. */
export function StartDialog({
  wanted: { kind },
  onClose,
}: {
  wanted: Wanted;
  onClose: () => void;
}) {
  const isComparison = kind === 'compare';
  const { data: extensions } = useGetExtensionsQuery();
  const [saveId] = useState(() => crypto.randomUUID()); // The same for a retry.
  const [assistant, setAssistant] = useState(isComparison ? 'calendar' : '');
  const [repeats, setRepeats] = useState('3');
  const [most, setMost] = useState('1');
  const [failure, setFailure] = useState<Failure | null>(null);
  const [start, { isLoading }] = useStartTestMutation();
  const expected = useGetExpectedQuery({ kind, assistant, repeats: Number(repeats) });
  const questions = expected.data?.questions ?? 0;
  const isMostRight = /^\d+([.]\d{1,2})?$/.test(most) && Number(most) > 0 && Number(most) <= 100;

  // Emails are written in fixed steps, so there is no wording to compare.
  const names = Object.entries(extensions?.names ?? {})
    .filter(([key]) => !isComparison || key !== 'email')
    .map(([value, label]) => ({ value, label }));

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLoading || !isMostRight) return;
    const proposed = String(new FormData(event.currentTarget).get('proposed') ?? '');
    const result = await saveWithRetry(() =>
      start({
        save_id: saveId,
        kind,
        assistant,
        repeats: Number(repeats),
        most_usd: most,
        ...(isComparison && { proposed }),
      }),
    );
    if ('failure' in result) setFailure(result.failure);
    else onClose();
  }

  return (
    <Dialog title={isComparison ? 'Compare two wordings' : 'Test the assistants'} onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void submit(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not started.">
            {failure.message || failure.title}
          </Notice>
        )}
        <FormField label="Assistant">
          {(control) => (
            <Select
              {...control}
              data-autofocus
              value={assistant}
              options={[
                ...(isComparison ? [] : [{ value: '', label: 'All that come with Lumi' }]),
                ...names,
              ]}
              onChange={(event) => setAssistant(event.target.value)}
            />
          )}
        </FormField>
        {isComparison && (
          <FormField
            label="Proposed instructions"
            help="They start as the instructions of now. Change them here. The assistant itself stays as it is."
          >
            {(control) => (
              <textarea
                {...control}
                key={`${assistant} ${expected.data ? 'loaded' : ''}`}
                name="proposed"
                rows={8}
                maxLength={8000}
                className={styles.text}
                defaultValue={expected.data?.instructions}
              />
            )}
          </FormField>
        )}
        <FormField
          label="Ask each question"
          help="No two answers are the same. Asking more often makes the result surer, and dearer."
        >
          {(control) => (
            <Select
              {...control}
              value={repeats}
              options={REPEATS.map((value) => ({
                value,
                label: value === '1' ? 'once' : `${value} times`,
              }))}
              onChange={(event) => setRepeats(event.target.value)}
            />
          )}
        </FormField>
        <FormField
          label="Stop when it has cost (USD)"
          name="most"
          inputMode="decimal"
          required
          value={most}
          error={isMostRight ? undefined : 'Enter an amount between 0.01 and 100.'}
          onChange={(event) => setMost(event.target.value.replace(',', '.'))}
        />
        <p role="status">
          {expected.isFetching
            ? 'Working out the price…'
            : questions === 0
              ? 'There are no test questions for this assistant yet. Add some first, in the card “Questions for your own assistants”.'
              : `${questions} questions. This will cost about ${showUsd(expected.data?.usd ?? '0')}. It uses invented data only.`}
        </p>
        <div className={styles.actions}>
          <Button type="submit" icon="play" loading={isLoading} disabled={questions === 0}>
            Start
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Every question with its answers and grades. The worst come first. */
export function AnswersDialog({ test, onClose }: { test: QualityTest; onClose: () => void }) {
  const { data, error, refetch } = useGetTestQuery(test.id);
  const [remove, { isLoading, error: problem }] = useRemoveTestMutation();
  const cases = new Map<string, TestAnswer[]>();
  for (const answer of data?.answers ?? []) {
    cases.set(answer.case_id, [...(cases.get(answer.case_id) ?? []), answer]);
  }
  const mean = (answers: TestAnswer[]) =>
    answers.reduce((sum, { score }) => sum + score, 0) / answers.length;
  const ordered = [...cases.values()].sort((a, b) => mean(a) - mean(b));

  async function erase() {
    const { error: failed } = await remove(test.id);
    if (!failed) onClose();
  }

  return (
    <Dialog title="Each answer" size="wide" onClose={onClose}>
      <div className={styles.form}>
        {!data && !error && <ListSkeleton label="Loading the answers…" />}
        {!data && error && (
          <NotLoaded title="Could not load the answers" error={error} onRetry={refetch} />
        )}
        {problem && (
          <Notice tone="error" icon="circle-alert" title="Not deleted.">
            {toFailure(problem).title}
          </Notice>
        )}
        {data?.kind === 'compare' && (
          <details className={styles.answer}>
            <summary>The two wordings</summary>
            <h3>Now</h3>
            <p>{data.old}</p>
            <h3>Proposed</h3>
            <p>{data.new}</p>
          </details>
        )}
        {data && ordered.length === 0 && <p>There are no answers yet.</p>}
        {ordered.map((answers) => (
          <details key={answers[0]?.case_id} className={styles.answer}>
            <summary>
              {answers[0]?.question}{' '}
              <Pill
                tone={mean(answers) >= 0.7 ? 'success' : mean(answers) > 0.4 ? 'warning' : 'error'}
              >
                {mean(answers).toFixed(2)}
              </Pill>
            </summary>
            {answers.map((answer) => (
              <div key={`${answer.side} ${answer.number}`}>
                <h3>
                  {data?.kind === 'compare' && (answer.side === 'old' ? 'Now · ' : 'Proposed · ')}
                  Try {answer.number + 1} · {answer.score.toFixed(2)}
                </h3>
                <p>{answer.answer}</p>
                {answer.wrong.length > 0 && <p>Failed: {answer.wrong.join(' · ')}</p>}
                {answer.why && <p>The judge: {answer.why}</p>}
              </div>
            ))}
          </details>
        ))}
        {data && data.status !== 'running' && data.status !== 'waiting' && (
          <div className={styles.actions}>
            <Button variant="ghost" icon="trash-2" loading={isLoading} onClick={() => void erase()}>
              Delete this test
            </Button>
          </div>
        )}
      </div>
    </Dialog>
  );
}
