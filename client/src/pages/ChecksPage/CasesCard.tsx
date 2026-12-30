import { useState, type SyntheticEvent } from 'react';
import {
  useChangeCaseMutation,
  useGetCasesQuery,
  useRemoveCaseMutation,
  useWriteCasesMutation,
} from '@/api/monitoringApi';
import { useGetExtensionsQuery } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { Failure } from '@/types/failure';
import type { OwnCase } from '@/types/monitoring';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import styles from './Checks.module.scss';

/** Test questions for the user's own assistants. A model writes them, and the user decides. */
export function CasesCard({ canChange }: { canChange: boolean }) {
  const { data: extensions } = useGetExtensionsQuery();
  const own = Object.entries(extensions?.names ?? {}).filter(([key]) => key.startsWith('own:'));
  const [chosen, setChosen] = useState('');
  const assistant = chosen || (own[0]?.[0] ?? '');
  return (
    <section className={styles.card} aria-labelledby="cases">
      <h2 id="cases">Questions for your own assistants</h2>
      <p>
        An assistant that you have made has no test yet. A model can write questions for it. Each
        counts only after you have read it and switched it on.
      </p>
      {own.length === 0 ? (
        <p>You have no own assistants. Make one on the Assistants &amp; tools screen.</p>
      ) : (
        <>
          <Select
            aria-label="Your assistant"
            value={assistant}
            options={own.map(([value, label]) => ({ value, label }))}
            onChange={(event) => setChosen(event.target.value)}
          />
          <Cases key={assistant} assistant={assistant} canChange={canChange} />
        </>
      )}
    </section>
  );
}

function Cases({ assistant, canChange }: { assistant: string; canChange: boolean }) {
  const { data: cases, error } = useGetCasesQuery(assistant);
  const [write, { isLoading }] = useWriteCasesMutation();
  const [change] = useChangeCaseMutation();
  const [remove] = useRemoveCaseMutation();
  const [edited, setEdited] = useState<OwnCase | null>(null);
  const toast = useToast();

  async function tell(action: Promise<{ error?: unknown }>) {
    const { error: problem } = await action;
    if (!problem) return;
    const { title, message } = toFailure(problem);
    toast({ tone: 'error', text: `Not done. ${message || title}` });
  }
  async function save(value: OwnCase): Promise<Failure | null> {
    const result = await saveWithRetry(() => change(value));
    return 'failure' in result ? result.failure : null;
  }

  return (
    <>
      {error && <p role="alert">The questions could not be loaded. {toFailure(error).title}</p>}
      {cases && cases.length > 0 && (
        <ul className={styles.cases}>
          {cases.map((item) => (
            <li key={item.id}>
              <label>
                <input
                  type="checkbox"
                  checked={item.is_on}
                  disabled={!canChange}
                  onChange={(event) => void tell(change({ ...item, is_on: event.target.checked }))}
                />
                <span>
                  {item.question}
                  <small>Good: {item.good}</small>
                </span>
              </label>
              <Button
                variant="ghost"
                icon="pencil"
                aria-label={`Change “${item.question}”`}
                disabled={!canChange}
                onClick={() => setEdited(item)}
              />
              <Button
                variant="ghost"
                icon="trash-2"
                aria-label={`Remove “${item.question}”`}
                disabled={!canChange}
                onClick={() => void tell(remove(item.id))}
              />
            </li>
          ))}
        </ul>
      )}
      <Button
        variant="secondary"
        icon="sparkles"
        loading={isLoading}
        disabled={!canChange}
        onClick={() => void tell(write({ assistant, count: 8 }))}
      >
        {cases?.length ? 'Write 8 more' : 'Write 8 questions'}
      </Button>
      {edited && <CaseDialog value={edited} onSave={save} onClose={() => setEdited(null)} />}
    </>
  );
}

interface CaseDialogProps {
  value: OwnCase;
  onSave: (value: OwnCase) => Promise<Failure | null>;
  onClose: () => void;
}

function CaseDialog({ value, onSave, onClose }: CaseDialogProps) {
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    const form = new FormData(event.currentTarget);
    setIsSaving(true);
    const problem = await onSave({
      ...value,
      question: String(form.get('question')).trim(),
      good: String(form.get('good')).trim(),
      changes: form.has('changes'),
    });
    setIsSaving(false);
    setFailure(problem);
    if (!problem) onClose();
  }

  return (
    <Dialog title="Change the question" onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void save(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.message || failure.title}
          </Notice>
        )}
        <FormField
          label="Question"
          name="question"
          required
          maxLength={4000}
          defaultValue={value.question}
          data-autofocus
        />
        <FormField
          label="What a good answer does"
          name="good"
          required
          maxLength={2000}
          defaultValue={value.good}
          help="The judge compares each answer with this."
        />
        <label className={styles.switch}>
          <input type="checkbox" name="changes" defaultChecked={value.changes} />A good answer
          changes the calendar, tasks or notes
        </label>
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
