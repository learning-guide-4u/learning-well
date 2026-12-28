import { useEffect, useRef, useState } from 'react';
import { useForm, useWatch, type FieldErrors, type Resolver } from 'react-hook-form';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { ConflictDialog } from '@/components/organisms/ConflictDialog/ConflictDialog';
import type { Conflict, Project, Task, TaskChanges } from '@/types/api';
import type { Failure } from '@/types/failure';
import { formatDue } from '@/utils/dates';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { TRIES, type SaveResult } from '@/utils/saveWithRetry';
import { MAX_NOTES, taskSchema, toChanges, toValues, type TaskValues } from '@/utils/tasks';
import styles from './TaskForm.module.scss';

export interface TaskSave {
  /** The task to change, or null to create one. */
  id: string | null;
  baseVersion: number;
  saveId: string;
  changes: TaskChanges;
  onRetry: (attempt: number) => void;
}

interface TaskFormProps {
  task: Task | null;
  projects: Project[];
  /** False while the backend cannot be reached. */
  canSave: boolean;
  onSave: (save: TaskSave) => Promise<SaveResult<Task>>;
  onSaved: (task: Task) => void;
  onClose: () => void;
  /** Missing for a new task. */
  onDelete?: () => void;
}

/** What the user typed and has not saved, with the task as it was when they started. */
interface Draft {
  values: TaskValues;
  base: Task | null;
  /** Kept with the draft, so that a new task is never created twice. */
  saveId: string;
}

const PRIORITIES = [
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
];
const ZONES = Intl.supportedValuesOf('timeZone');
const isSame = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);

export function TaskForm(props: TaskFormProps) {
  const { task, projects, canSave, onSave, onSaved, onClose, onDelete } = props;
  const draftName = `task.${task?.id ?? 'new'}`;
  const [restored] = useState(() => loadDraft<Draft>(draftName));
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isDeciding, setIsDeciding] = useState(false);
  const [attempt, setAttempt] = useState(1);
  const element = useRef<HTMLFormElement>(null);

  const checkValues: Resolver<TaskValues> = (values) => {
    const errors: FieldErrors<TaskValues> = {};
    for (const { path, message } of taskSchema.safeParse(values).error?.issues ?? []) {
      errors[path[0] as keyof TaskValues] ??= { type: 'check', message };
    }
    // The browser gives an impossible date, such as 31 February, as an empty value.
    const date = element.current?.elements.namedItem('date');
    if (date instanceof HTMLInputElement && date.validity.badInput) {
      errors.date = { type: 'check', message: 'That date does not exist' };
    }
    return Object.keys(errors).length > 0 ? { values: {}, errors } : { values, errors: {} };
  };

  const form = useForm<TaskValues>({
    mode: 'onTouched',
    resolver: checkValues,
    // A newer version from the backend is shown, but never replaces what the user is typing.
    values: toValues(task),
    resetOptions: { keepDirtyValues: true, keepErrors: true },
  });
  const { errors, isDirty, isSubmitting } = form.formState;
  const { register, reset } = form;
  const hasTime = useWatch({ control: form.control, name: 'time' }) !== '';

  useEffect(() => {
    if (restored) reset(restored.values, { keepDefaultValues: true });
  }, [restored, reset]);

  /** Keeps the typed text in this tab, so that it survives closing, a reload or a new sign-in. */
  function keepDraft() {
    const draft = loadDraft<Draft>(draftName);
    const base = draft ? draft.base : task;
    const values = form.getValues();
    if (isSame(values, toValues(base))) clearDraft(draftName);
    else saveDraft(draftName, { values, base, saveId: draft?.saveId ?? crypto.randomUUID() });
  }

  /** After a conflict, `from` is the version that was saved elsewhere. */
  async function save(values: TaskValues, from?: Task) {
    setFailure(null);
    const draft = loadDraft<Draft>(draftName);
    const base = from ?? (draft ? draft.base : task);
    const saveOnce = (target: Task | null, changes: TaskChanges, version: number) =>
      onSave({
        id: target?.id ?? null,
        baseVersion: version,
        changes,
        saveId: (!target && draft?.saveId) || crypto.randomUUID(),
        onRetry: setAttempt,
      });
    let result = await saveOnce(base, toChanges(values, toValues(base)), base?.version ?? 1);
    if (!base && 'data' in result) {
      // An earlier try may have created the task before the user typed more.
      const rest = toChanges(values, toValues(result.data));
      if (Object.keys(rest).length > 0) {
        result = await saveOnce(result.data, rest, result.data.version);
      }
    }
    setAttempt(1);
    if ('failure' in result) {
      showFailure(result.failure);
      return;
    }
    finish(result.data, values);
  }

  function showFailure(problem: Failure) {
    setFailure(problem);
    setIsDeciding(problem.conflict !== undefined);
    for (const { field, message } of problem.fields) {
      const name = field === 'due' ? 'date' : field;
      if (name in form.getValues()) form.setError(name as keyof TaskValues, { message });
    }
  }

  function finish(saved: Task, sent: TaskValues) {
    clearDraft(draftName);
    const typed = form.getValues();
    reset(toValues(saved));
    if (!isSame(typed, sent)) {
      // The user went on typing during the save. That text is a new change to the saved task.
      const draft: Draft = { values: typed, base: saved, saveId: crypto.randomUUID() };
      saveDraft(`task.${saved.id}`, draft);
      reset(typed, { keepDefaultValues: true });
    }
    onSaved(saved);
  }

  function decide(choice: 'mine' | 'theirs' | 'combined', { theirs, combined }: Conflict) {
    const saved = theirs as Task;
    setFailure(null);
    if (choice === 'theirs') {
      finish(saved, form.getValues());
      return;
    }
    // Only what the user changed. The other fields keep what was saved elsewhere.
    const mine = form.getValues();
    const before = toValues(loadDraft<Draft>(draftName)?.base ?? task);
    const changed = Object.entries(mine).filter(
      ([name, value]) => value !== before[name as keyof TaskValues],
    );
    const values =
      choice === 'combined' && combined
        ? toValues(combined as Task)
        : { ...toValues(saved), ...Object.fromEntries(changed) };
    reset(values, { keepDefaultValues: true });
    saveDraft(draftName, { values, base: saved, saveId: crypto.randomUUID() });
    void save(values, saved);
  }

  function discard() {
    clearDraft(draftName);
    onClose();
  }

  const conflict = failure?.conflict;
  const projectOptions = [
    { value: '', label: 'No project' },
    ...projects.map(({ id, title }) => ({ value: id, label: title })),
  ];
  const projectId = task?.project_id;
  if (projectId && !projects.some(({ id }) => id === projectId)) {
    projectOptions.push({ value: projectId, label: 'A project in the trash' });
  }
  const zone = toValues(task).zone;

  return (
    <form
      ref={element}
      className={styles.form}
      noValidate
      onChange={keepDraft}
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave && !isSubmitting) void form.handleSubmit((values) => save(values))(event);
      }}
    >
      {restored && isDirty && (
        <p role="status" className={styles.note}>
          Your unsaved changes are back. Choose Cancel to discard them.
        </p>
      )}
      {failure && !conflict && (
        <Notice tone="error" icon="circle-alert" title="Not saved.">
          {failure.title} {failure.message} Your text is kept here.
        </Notice>
      )}
      {conflict && (
        <Notice tone="warning" icon="refresh-cw" title={failure.title}>
          Nothing is saved until you choose.
        </Notice>
      )}
      {conflict && (
        <Button variant="secondary" onClick={() => setIsDeciding(true)}>
          Choose what to keep
        </Button>
      )}
      {conflict && isDeciding && (
        <ConflictDialog
          conflict={conflict}
          projects={new Map(projects.map(({ id, title }) => [id, title]))}
          onChoose={(choice) => decide(choice, conflict)}
          onClose={() => setIsDeciding(false)}
        />
      )}
      <FormField
        label="Title"
        required
        autoComplete="off"
        data-autofocus
        error={errors.title?.message}
        {...register('title')}
      />
      <div className={styles.pair}>
        <FormField
          label="Due date"
          type="date"
          error={errors.date?.message}
          {...register('date')}
        />
        <FormField
          label="Time (optional)"
          type="time"
          error={errors.time?.message}
          {...register('time', { deps: ['date'] })}
        />
      </div>
      {/* A whole day is the same in every zone, so only a time needs one. */}
      {hasTime && (
        <FormField label="Time zone">
          {(control) => (
            <Select
              {...control}
              {...register('zone')}
              options={ZONES.includes(zone) ? ZONES : [zone, ...ZONES]}
            />
          )}
        </FormField>
      )}
      <div className={styles.pair}>
        <FormField label="Project">
          {(control) => (
            <Select {...control} {...register('project_id')} options={projectOptions} />
          )}
        </FormField>
        <FormField label="Priority">
          {(control) => <Select {...control} {...register('priority')} options={PRIORITIES} />}
        </FormField>
      </div>
      <FormField label="Notes" help={`Up to ${MAX_NOTES} characters`} error={errors.notes?.message}>
        {(control) => (
          <textarea {...control} {...register('notes')} rows={5} className={styles.notes} />
        )}
      </FormField>
      <p role="status" className={styles.note}>
        {isSubmitting && attempt > 1 && `Retrying ${attempt} of ${TRIES}. Nothing is saved twice.`}
        {!isSubmitting && !canSave && 'The backend cannot be reached. Your text is kept here.'}
        {!isSubmitting &&
          canSave &&
          task &&
          `Version ${task.version} · saved ${formatDue({ at: task.updated_at, zone })}`}
      </p>
      <div className={styles.actions}>
        {onDelete && (
          <Button variant="ghost" icon="trash-2" disabled={!canSave} onClick={onDelete}>
            Delete
          </Button>
        )}
        <span />
        <Button variant="secondary" onClick={discard}>
          Cancel
        </Button>
        <Button type="submit" disabled={!canSave || (!isDirty && !!task)} loading={isSubmitting}>
          {isSubmitting ? 'Saving…' : 'Save'}
        </Button>
      </div>
    </form>
  );
}
