import { useState, type SyntheticEvent } from 'react';
import {
  useGetContradictionsQuery,
  useGetQualityQuery,
  useRemoveQuestionMutation,
  useRunQuestionsMutation,
  useSaveQuestionMutation,
} from '@/api/documentsApi';
import noConflict from '@/assets/illustrations/ill-conflict.svg';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { ContradictionCard } from '@/components/organisms/ContradictionCard/ContradictionCard';
import { PassageDialog } from '@/components/organisms/PassageDialog/PassageDialog';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Quality, QualityRun, Side, TestQuestion } from '@/types/documents';
import type { Failure } from '@/types/failure';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './QualityPage.module.scss';

const FRESH = { refetchOnMountOrArgChange: true };
const VIEWS = ['open', 'decided'] as const;
const NEW_QUESTION = { question: '', file: '', text: '' };

type Edited = Omit<TestQuestion, 'place'>;

const showChange = (change: number) =>
  change === 0 ? 'no change' : `${change > 0 ? '▲' : '▼'} ${Math.abs(change).toFixed(2)}`;

/** Where the documents disagree, and how good the search is with the user's own questions. */
export default function QualityPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const contradictions = useGetContradictionsQuery(undefined, FRESH);
  const quality = useGetQualityQuery(undefined, FRESH);
  const showSkeleton = useSkeleton(contradictions.isLoading || quality.isLoading);
  const [runQuestions, { isLoading: isRunning }] = useRunQuestionsMutation();
  const [removeQuestion] = useRemoveQuestionMutation();
  const [saveQuestion] = useSaveQuestionMutation();
  const [view, setView] = useState<(typeof VIEWS)[number]>('open');
  const [opened, setOpened] = useState<Side | null>(null);
  const [edited, setEdited] = useState<Edited | null>(null);
  const toast = useToast();
  const error = contradictions.error ?? quality.error;

  if (showSkeleton) return <ListSkeleton label="Loading contradictions and scores…" />;
  if (!contradictions.data || !quality.data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load this page"
        action={
          <Button
            variant="secondary"
            icon="refresh-cw"
            onClick={() => {
              void contradictions.refetch();
              void quality.refetch();
            }}
          >
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  const { questions, runs } = quality.data;
  const isOpen = view === 'open';
  const all = contradictions.data;
  const shown = all.filter(({ status }) => (status === 'open') === isOpen);
  const open = all.filter(({ status }) => status === 'open').length;
  const add = () => setEdited({ id: crypto.randomUUID(), ...NEW_QUESTION });

  async function run() {
    const { error: problem } = await runQuestions();
    if (problem) toast({ tone: 'error', text: `Not measured. ${toFailure(problem).title}` });
  }

  async function save(question: Edited): Promise<Failure | null> {
    const result = await saveWithRetry(() => saveQuestion(question));
    return 'failure' in result ? result.failure : null;
  }

  async function remove({ id, question, file, text }: TestQuestion) {
    const result = await saveWithRetry(() => removeQuestion(id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not removed. ${result.failure.title}` });
      return;
    }
    toast({
      text: 'The question is no longer in your set',
      action: { label: 'Undo', onClick: () => void save({ id, question, file, text }) },
    });
  }

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Where the documents disagree, and how good the search is.</p>
        <Button
          icon="play"
          loading={isRunning}
          disabled={isOffline || questions.length === 0}
          onClick={() => void run()}
        >
          Run my question set
        </Button>
      </div>
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This page may be out of date. Lumi tries again.</ListNotice>
      )}
      <section className={styles.section} aria-labelledby="contradictions">
        <div className={styles.top}>
          <h2 id="contradictions">Contradictions</h2>
          <SegmentedControl
            label="Which contradictions"
            options={VIEWS}
            describe={(name) =>
              name === 'open' ? `Open (${open})` : `Decided (${all.length - open})`
            }
            value={view}
            onChange={setView}
          />
        </div>
        {shown.length === 0 ? (
          <ListState
            image={noConflict}
            title={isOpen ? 'No open contradictions' : 'Nothing decided yet'}
          >
            {isOpen
              ? 'When two documents say different things about the same, both appear here side by side.'
              : 'What you mark as correct or ignore is kept here, and you can change your mind.'}
          </ListState>
        ) : (
          shown.map((item) => (
            <ContradictionCard
              key={item.id}
              contradiction={item}
              canSave={!isOffline}
              onOpen={setOpened}
            />
          ))
        )}
      </section>
      <section className={styles.section} aria-labelledby="quality">
        <div className={styles.top}>
          <h2 id="quality">How good the search is</h2>
          <Button variant="secondary" icon="plus" disabled={isOffline} onClick={add}>
            Add a question
          </Button>
        </div>
        {questions.length === 0 && runs.length === 0 ? (
          <ListState image={emptyList} title="Your question set is empty">
            Add questions of which you know the answer and the file that holds it. Lumi asks them
            all, and you see whether it finds the right place.
          </ListState>
        ) : (
          <div className={styles.columns}>
            {runs.length > 0 ? (
              <ScoreChart quality={quality.data} />
            ) : (
              <p>Press “Run my question set” to get your first score. It costs nothing.</p>
            )}
            <Questions
              questions={questions}
              canSave={!isOffline}
              onEdit={setEdited}
              onRemove={(question) => void remove(question)}
            />
          </div>
        )}
      </section>
      {opened && (
        <PassageDialog
          passageKey={opened.passage}
          marked={opened.quote}
          onClose={() => setOpened(null)}
        />
      )}
      {edited && <QuestionDialog value={edited} onSave={save} onClose={() => setEdited(null)} />}
    </div>
  );
}

/** A point for each run, from 0 at the bottom to 1 at the top. A table says the same. */
function ScoreChart({ quality: { questions, runs, month_change: month } }: { quality: Quality }) {
  const last = runs.at(-1) as QualityRun;
  const change = month ?? last.change;
  const position = (index: number) => (runs.length === 1 ? 50 : (100 * index) / (runs.length - 1));
  const newMethods = runs.flatMap((run, index) => (run.is_new_method ? [index + 1] : []));
  const describe = (run: QualityRun, index: number) =>
    `Run ${index + 1}, ${whenOf(run.made_at)}: ${run.score.toFixed(2)}, ${run.found} of ${run.asked} found, ${run.method}`;
  return (
    <figure className={styles.chart}>
      <figcaption>
        <h3>Search quality over time</h3>
        <p>
          <strong>{last.score.toFixed(2)}</strong> latest
          {change !== null &&
            ` · ${showChange(change)} ${month === null ? 'since the last run' : 'in a month'}`}
        </p>
      </figcaption>
      <div className={styles.plot} aria-hidden="true">
        <span>1</span>
        <span>0</span>
        <div>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            <polyline
              points={runs.map((run, i) => `${position(i)},${100 - 100 * run.score}`).join(' ')}
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          {runs.map((run, index) => (
            <i
              key={run.id}
              title={describe(run, index)}
              data-new={run.is_new_method || undefined}
              style={{ left: `${position(index)}%`, bottom: `${100 * run.score}%` }}
            />
          ))}
        </div>
      </div>
      <p>
        Score on your own {questions.length} {questions.length === 1 ? 'question' : 'questions'}. 1
        means that the right place always came first, and a half that it came second.
        {newMethods.length > 0 &&
          ` The way of searching changed in run ${newMethods.join(', ')} (white points).`}
      </p>
      <details>
        <summary>Show all runs as a table</summary>
        <div className={styles.table} role="region" aria-label="All runs" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Score</th>
                <th scope="col">Found</th>
                <th scope="col">Way of searching</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run, index) => (
                <tr key={run.id}>
                  <th scope="row">
                    {index + 1} · {whenOf(run.made_at)}
                  </th>
                  <td data-label="Score">{run.score.toFixed(2)}</td>
                  <td data-label="Found">
                    {run.found} of {run.asked}
                  </td>
                  <td data-label="Way of searching">{run.method}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

interface QuestionsProps {
  questions: TestQuestion[];
  canSave: boolean;
  onEdit: (question: Edited) => void;
  onRemove: (question: TestQuestion) => void;
}

function Questions({ questions, canSave, onEdit, onRemove }: QuestionsProps) {
  return (
    <div className={styles.table} role="region" aria-label="Your question set" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">Question in your set</th>
            <th scope="col">Found?</th>
            <th scope="col">
              <span className="visually-hidden">Change</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {questions.map((item) => (
            <tr key={item.id}>
              <th scope="row">
                {item.question}
                <small>{item.file ? `Answer in ${item.file}` : 'Has no answer'}</small>
              </th>
              <td>
                <Pill
                  dot
                  tone={item.place === null ? 'neutral' : item.place > 0 ? 'success' : 'error'}
                >
                  {item.place === null
                    ? 'Not asked yet'
                    : item.place === 0
                      ? 'No'
                      : item.place === 1
                        ? 'Yes'
                        : `Yes, place ${item.place}`}
                </Pill>
              </td>
              <td>
                <Button
                  variant="ghost"
                  icon="pencil"
                  aria-label={`Change “${item.question}”`}
                  disabled={!canSave}
                  onClick={() =>
                    onEdit({
                      id: item.id,
                      question: item.question,
                      file: item.file,
                      text: item.text,
                    })
                  }
                />
                <Button
                  variant="ghost"
                  icon="trash-2"
                  aria-label={`Remove “${item.question}”`}
                  disabled={!canSave}
                  onClick={() => onRemove(item)}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface QuestionDialogProps {
  value: Edited;
  onSave: (question: Edited) => Promise<Failure | null>;
  onClose: () => void;
}

function QuestionDialog({ value, onSave, onClose }: QuestionDialogProps) {
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isMissing, setIsMissing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  async function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    const values = new FormData(event.currentTarget);
    const read = (name: string) => String(values.get(name)).trim();
    const question = read('question');
    setIsMissing(!question);
    if (!question) return;
    setIsSaving(true);
    const problem = await onSave({
      id: value.id,
      question,
      file: read('file'),
      text: read('text'),
    });
    setIsSaving(false);
    setFailure(problem);
    if (!problem) onClose();
  }

  return (
    <Dialog title={value.question ? 'Change the question' : 'Add a question'} onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void save(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.title} {failure.message}
          </Notice>
        )}
        <FormField
          label="Question"
          name="question"
          required
          maxLength={2000}
          defaultValue={value.question}
          error={isMissing ? 'Enter a question.' : undefined}
          data-autofocus
        />
        <FormField
          label="File with the answer"
          name="file"
          maxLength={400}
          defaultValue={value.file}
          placeholder="budget_final.xlsx"
          help="Leave it empty if your documents have no answer. Then finding nothing is right."
        />
        <FormField
          label="Words in the right place (optional)"
          name="text"
          maxLength={400}
          defaultValue={value.text}
          help="Then only a passage with these words counts, not just any place in the file."
        />
        <div className={styles.actions}>
          <Button type="submit" loading={isSaving}>
            Save
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
