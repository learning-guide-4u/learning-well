import { useState, type SyntheticEvent } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Failure } from '@/types/failure';
import type { Reminder, ReminderValues } from '@/types/work';
import { localZone, toInstant, wallClock } from '@/utils/dates';
import {
  firstDay,
  REPEATS,
  repeatName,
  RULES,
  showRule,
  toRepeat,
  type RepeatName,
} from '@/utils/work';
import styles from './ReminderForm.module.scss';

interface ReminderFormProps {
  /** Null for a new one. */
  reminder: Reminder | null;
  canSave: boolean;
  /** With `force`, the user wants their own version, although it was changed somewhere else. */
  onSave: (values: ReminderValues, force: boolean) => Promise<Failure | null>;
  onDelete: () => Promise<Failure | null>;
  onClose: () => void;
}

/** A repeat that the form does not offer. It stays as it is until the user chooses another one. */
const OWN = 'own';
const HOUR_MS = 3_600_000;
const RULE_NAMES = Object.keys(RULES) as Reminder['missed'][];

export function ReminderForm(props: ReminderFormProps) {
  const { reminder, canSave, onSave, onDelete, onClose } = props;
  const zone = reminder?.start.zone ?? localZone();
  // A new reminder is suggested for the next full hour.
  const [start] = useState(() =>
    wallClock(
      reminder ? Date.parse(reminder.start.at) : Math.ceil(Date.now() / HOUR_MS + 0.1) * HOUR_MS,
      zone,
    ),
  );
  const [errors, setErrors] = useState<Partial<Record<'title' | 'date' | 'time', string>>>({});
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const known = reminder ? repeatName(reminder.repeat) : '';

  async function save(form: HTMLFormElement, force: boolean) {
    const data = new FormData(form);
    const text = (name: string) => String(data.get(name) ?? '');
    const repeat = text('repeat') as RepeatName | typeof OWN;
    const date = repeat === OWN ? text('date') : firstDay(text('date') || '1970-01-01', repeat);
    const at = text('time') ? toInstant(date, text('time'), zone) : null;
    const isSameTime = reminder && at && Date.parse(at) === Date.parse(reminder.start.at);
    const found: typeof errors = {};
    if (!text('title').trim()) found.title = 'Enter what to remind you of';
    if (!text('date')) found.date = 'Enter a day';
    else if (!text('time')) found.time = 'Enter a time';
    else if (!at) found.time = 'The clocks skip this time on that day. Choose another one';
    else if (repeat === '' && Date.parse(at) <= Date.now() && !isSameTime) {
      found.time = 'This time has passed already';
    }
    setErrors(found);
    const [first] = Object.keys(found);
    if (first || !at) {
      form.querySelector<HTMLInputElement>(`[name="${first}"]`)?.focus();
      return;
    }
    setIsSaving(true);
    const values: ReminderValues = {
      title: text('title').trim(),
      what: 'reminder',
      start: { at, zone },
      repeat: repeat === OWN ? (reminder?.repeat ?? null) : toRepeat(repeat),
      missed: text('missed') as Reminder['missed'],
    };
    setFailure(await onSave(values, force));
    setIsSaving(false);
  }

  function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (canSave && !isSaving) void save(event.currentTarget, failure?.kind === 'changed_elsewhere');
  }

  const isConflict = failure?.kind === 'changed_elsewhere';
  return (
    <Dialog title={reminder ? 'Edit reminder' : 'New reminder'} onClose={onClose}>
      <form className={styles.form} onSubmit={submit} noValidate>
        <FormField
          label="Remind me to"
          name="title"
          required
          data-autofocus
          maxLength={200}
          autoComplete="off"
          defaultValue={reminder?.title}
          error={errors.title}
        />
        <div className={styles.pair}>
          <FormField
            label="Day"
            name="date"
            type="date"
            required
            max="2199-12-31"
            defaultValue={start.slice(0, 10)}
            error={errors.date}
          />
          <FormField
            label="Time"
            name="time"
            type="time"
            required
            defaultValue={start.slice(11, 16)}
            error={errors.time}
            help={zone === localZone() ? undefined : `In the zone ${zone}`}
          />
        </div>
        <FormField label="Repeat">
          {(control) => (
            <Select
              {...control}
              name="repeat"
              defaultValue={known ?? OWN}
              options={[
                ...(known === null && reminder ? [{ value: OWN, label: showRule(reminder) }] : []),
                ...Object.entries(REPEATS).map(([value, label]) => ({ value, label })),
              ]}
            />
          )}
        </FormField>
        <FormField
          label="If Lumi was off at that time"
          help="Late: each missed time rings when Lumi starts. Merge: they ring once, together. Drop: they only appear in the jobs."
        >
          {(control) => (
            <Select
              {...control}
              name="missed"
              defaultValue={reminder?.missed ?? 'late'}
              options={RULE_NAMES.map((value) => ({ value, label: RULES[value] }))}
            />
          )}
        </FormField>
        {failure && (
          <Notice tone="error" icon="circle-alert" title={failure.title}>
            {isConflict
              ? 'Save again to use your version, or close this window to keep the other one.'
              : `${failure.message} ${failure.fields.map(({ message }) => message).join(' ')}`}
          </Notice>
        )}
        <div className={styles.actions}>
          {reminder && (
            <Button
              variant="danger"
              icon="trash-2"
              disabled={!canSave}
              onClick={() => void onDelete().then(setFailure)}
            >
              Delete
            </Button>
          )}
          <span />
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={isSaving} disabled={!canSave}>
            {isConflict ? 'Save my version' : 'Save'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
