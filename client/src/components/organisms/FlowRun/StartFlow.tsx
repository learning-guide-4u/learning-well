import { useState, type SyntheticEvent } from 'react';
import { useStartFlowMutation } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { FlowRun, Workflow } from '@/types/workflows';
import type { Failure } from '@/types/failure';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './FlowRun.module.scss';

interface StartFlowProps {
  workflow: Workflow;
  /** Try it out, and change nothing. It need not be saved for that. */
  isDry: boolean;
  onStarted: (run: FlowRun) => void;
  onClose: () => void;
}

/** Asks what a run needs to know, and starts it. */
export function StartFlow({ workflow, isDry, onStarted, onClose }: StartFlowProps) {
  const [startFlow, { isLoading }] = useStartFlowMutation();
  const [saveId] = useState(() => crypto.randomUUID());
  const [failure, setFailure] = useState<Failure | null>(null);
  const names = Object.keys(workflow.variables);

  async function start(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLoading) return;
    const data = new FormData(event.currentTarget);
    const values = Object.fromEntries(names.map((name) => [name, String(data.get(name) ?? '')]));
    const result = await saveWithRetry(() =>
      startFlow({
        saveId,
        values,
        what: isDry ? { workflow } : { workflow_id: workflow.id },
        isDry,
        askModels: !isDry || data.has('ask_models'),
      }),
    );
    if ('failure' in result) setFailure(result.failure);
    else onStarted(result.data);
  }

  return (
    <Dialog title={isDry ? 'Simulate the workflow' : `Run “${workflow.title}”`} onClose={onClose}>
      <form className={styles.run} onSubmit={(event) => void start(event)}>
        <p>
          {isDry
            ? 'Lumi goes through the steps and shows what each one would do. Nothing is added, changed or sent, and each question counts as answered with yes.'
            : 'It runs now, for real. Lumi asks you where your rules or an approval step say so.'}
        </p>
        {names.map((name) => (
          <FormField
            key={name}
            label={name}
            name={name}
            autoComplete="off"
            defaultValue={workflow.variables[name]}
          />
        ))}
        {isDry && (
          <label className={styles.check}>
            <input type="checkbox" name="ask_models" defaultChecked />
            Really ask the language model. Without it the simulation costs nothing, and the texts
            are only placeholders.
          </label>
        )}
        {failure && (
          <Notice tone="error" icon="circle-alert" title={failure.title}>
            {failure.message} {failure.fields.map(({ message }) => message).join(' ')}
          </Notice>
        )}
        <div className={styles.actions}>
          <Button type="submit" icon={isDry ? 'eye' : 'play'} loading={isLoading} data-autofocus>
            {isDry ? 'Simulate' : 'Run now'}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
