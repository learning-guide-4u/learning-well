import { useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import { useGetModelsQuery } from '@/api/modelsApi';
import { useChangeRunMutation, useRunAgainMutation } from '@/api/runsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { OpenRun, Run, RunChanges, Template } from '@/types/runs';
import { isActive, TEMPLATES } from '@/utils/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './RunPanel.module.scss';

const CHECKS = [
  { value: '0', label: 'Not at all' },
  { value: '1', label: 'Once' },
  { value: '2', label: 'Up to 2 times' },
  { value: '3', label: 'Up to 3 times' },
];

interface RunPanelProps {
  open: OpenRun;
  /** The steps are on this page already. */
  isOnSteps?: boolean;
}

/**
 * The strip above a result. It says how far a run is, what is wrong with it, or that it is a replay,
 * and what the user can do about it. It is empty for a finished main run.
 */
export function RunPanel({ open, isOnSteps = false }: RunPanelProps) {
  const { run, steps, family } = open;
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [changeRun, { isLoading }] = useChangeRunMutation();
  const toast = useToast();

  async function change(what: 'resume' | 'stop' | 'keep') {
    const result = await saveWithRetry(() => changeRun({ id: run.id, what }));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not possible. ${result.failure.message}` });
    } else if (what === 'keep') toast({ text: 'This is the main result now' });
  }

  const button = (what: 'resume' | 'stop' | 'keep', icon: string, label: string) => (
    <Button
      variant="secondary"
      icon={icon}
      disabled={isOffline}
      loading={isLoading}
      onClick={() => void change(what)}
    >
      {label}
    </Button>
  );
  const toSteps = !isOnSteps && <Link to={`/runs?id=${run.id}`}>See the steps</Link>;

  if (isActive(run)) {
    const working = steps.filter(({ status }) => status === 'running').map(({ title }) => title);
    const done = steps.filter(({ status }) => status === 'done').length;
    return (
      <div className={styles.panel}>
        <Icon name="loader" spin />
        <p role="status">
          <strong>{working.length > 0 ? `${working.join(', ')}…` : 'Waiting for its turn…'}</strong>{' '}
          {done > 0 && `${done} ${done === 1 ? 'step is' : 'steps are'} done. `}
          {run.problem || 'You can leave this page. It goes on.'}
        </p>
        {button('stop', 'square', 'Stop')}
        {toSteps}
      </div>
    );
  }
  if (run.status !== 'done') {
    return (
      <div className={styles.panel} data-tone="warning">
        <Icon name="triangle-alert" />
        <p role="status">
          <strong>
            {run.status === 'partly' ? 'A part is missing.' : 'This did not get to its end.'}
          </strong>{' '}
          {run.problem} What is done stays, and is not done again.
        </p>
        {button('resume', 'play', 'Resume')}
        {toSteps}
      </div>
    );
  }
  const main = family.find((item) => item.is_main);
  if (run.is_main || !main) return null;
  return (
    <div className={styles.panel}>
      <Icon name="git-branch" />
      <p role="status">
        <strong>This is a replay.</strong> The main result is another one.
        {run.kind === 'meeting' && ' Its tasks are only added if you keep it.'}
      </p>
      {button('keep', 'check', 'Keep this one')}
      <Link to={`/runs?one=${main.id}&two=${run.id}`}>Compare both</Link>
    </div>
  );
}

interface AgainDialogProps {
  run: Run;
  /** Keep everything before this step. Without it, everything is done again. */
  from?: { key: string; title: string };
  onStarted: (run: Run) => void;
  onClose: () => void;
}

/** Does a run again beside the first one, with other wishes, another model or another template. */
export function AgainDialog({ run, from, onStarted, onClose }: AgainDialogProps) {
  const [saveId] = useState(() => crypto.randomUUID());
  const { data: models } = useGetModelsQuery();
  const [runAgain, { isLoading }] = useRunAgainMutation();
  const [failure, setFailure] = useState<Failure | null>(null);
  const { settings, kind } = run;
  const usable = models?.models.filter((model) => model.is_on && !model.problem) ?? [];

  async function start(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLoading) return;
    const values = new FormData(event.currentTarget);
    const read = (name: string) => String(values.get(name) ?? '').trim();
    const changes: RunChanges = {
      wish: read('wish'),
      model: read('model'),
      checks: Number(read('checks')),
      ...(kind === 'slides' && { template: read('template') as Template }),
    };
    const result = await saveWithRetry(() =>
      runAgain({ id: run.id, saveId, fromStep: from?.key ?? '', changes }),
    );
    if ('failure' in result) setFailure(result.failure);
    else {
      onClose();
      onStarted(result.data);
    }
  }

  return (
    <Dialog title={from ? 'Branch with changes' : 'Do it again'} onClose={onClose}>
      <form className={styles.form} onSubmit={(event) => void start(event)}>
        <p>
          {from
            ? `Everything before “${from.title}” is taken over. From there, it is done again.`
            : 'Everything is done again.'}{' '}
          The first result stays, and you can compare both.
        </p>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not started.">
            {failure.title} {failure.message}
          </Notice>
        )}
        <FormField
          label="What should be different?"
          help="In your own words. You can leave it empty."
        >
          {(control) => (
            <TextArea
              {...control}
              name="wish"
              rows={3}
              maxLength={2000}
              defaultValue={settings.wish}
              data-autofocus
            />
          )}
        </FormField>
        {kind === 'slides' && (
          <FormField label="Template">
            {(control) => (
              <Select
                {...control}
                name="template"
                options={TEMPLATES}
                defaultValue={settings.template}
              />
            )}
          </FormField>
        )}
        <FormField label="Model">
          {(control) => (
            <Select
              {...control}
              key={usable.length}
              name="model"
              options={[
                { value: '', label: 'Your default model' },
                ...usable.map(({ id, name }) => ({ value: id, label: name })),
              ]}
              defaultValue={settings.model ?? ''}
            />
          )}
        </FormField>
        <FormField
          label="Check and correct its own work"
          help="More checks take longer and cost more."
        >
          {(control) => (
            <Select
              {...control}
              name="checks"
              options={CHECKS}
              defaultValue={String(settings.checks ?? 1)}
            />
          )}
        </FormField>
        <div className={styles.actions}>
          <Button type="submit" icon="play" loading={isLoading}>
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
