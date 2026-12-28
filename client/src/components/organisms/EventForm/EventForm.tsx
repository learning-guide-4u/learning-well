import { useEffect, useState, type SyntheticEvent } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { ConflictDialog } from '@/components/organisms/ConflictDialog/ConflictDialog';
import { useSettled } from '@/hooks/useBrowser';
import type { EventSave } from '@/hooks/useEvents';
import type {
  CalendarEvent,
  CalendarItem,
  Due,
  EventChanges,
  Outcome,
  Phrase,
  Project,
} from '@/types/api';
import type { Failure } from '@/types/failure';
import {
  isElsewhere,
  placeOf,
  showMoment,
  showRepeat,
  showTimes,
  WEEKDAYS,
  weekdayOf,
} from '@/utils/calendar';
import { addDays, localZone, showDay, toInstant } from '@/utils/dates';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import {
  findProblems,
  followStart,
  monthlyOf,
  newValues,
  toEvent,
  toEventChanges,
  toEventValues,
  toRepeat,
  toRule,
  toTimes,
  weeksOf,
  type EventValues,
} from '@/utils/events';
import { toFailure, TRIES } from '@/utils/saveWithRetry';
import styles from './EventForm.module.scss';

/** One time of a saved event. */
export interface EventBase {
  event: CalendarEvent;
  item: CalendarItem;
}

interface EventFormProps {
  /** Null for a new event. */
  base: EventBase | null;
  /** The day for a new event. */
  day: string;
  projects: Project[];
  /** False while the backend cannot be reached. */
  canSave: boolean;
  /** Without a base, a new event is made. Returns null if the user changed their mind. */
  onSave: (
    base: EventBase | null,
    changes: EventChanges,
    saveId: string,
    onRetry: (attempt: number) => void,
  ) => Promise<EventSave | null>;
  onPreview: (base: EventBase | null, changes: EventChanges) => Promise<Outcome | null>;
  onRead: (text: string) => Promise<{ data?: Phrase; error?: unknown }>;
  onSaved: (saved: Extract<EventSave, { data: unknown }>['data'], changes: EventChanges) => void;
  onClose: () => void;
}

/** What the user typed and has not saved, with the event as it was when they started. */
interface Draft {
  values: EventValues;
  base: EventBase | null;
  /** Kept with the draft, so that a new event is never made twice. */
  saveId: string;
}

const ZONES = Intl.supportedValuesOf('timeZone');
const UNITS = { day: 'Days', week: 'Weeks', month: 'Months', year: 'Years' };
/** Where a problem that the backend found belongs in the form. */
const FIELDS: Record<string, keyof EventValues> = {
  start: 'startDate',
  end: 'endDate',
  repeat: 'every',
  attendees: 'people',
};

export function EventForm(props: EventFormProps) {
  const { day, projects, canSave, onSave, onPreview, onRead, onSaved, onClose } = props;
  const name = `event.${props.base ? `${props.base.event.id}.${props.base.item.day}` : 'new'}`;
  const [restored] = useState(() => loadDraft<Draft>(name));
  const [draft, setDraft] = useState<Draft>(
    () =>
      restored ?? {
        base: props.base,
        values: props.base ? toEventValues(props.base.event, props.base.item) : newValues(day),
        saveId: crypto.randomUUID(),
      },
  );
  const { values, base } = draft;
  const [saved] = useState(() => (base ? toEventValues(base.event, base.item) : null));
  const changes = saved ? toEventChanges(values, saved) : toEvent(values);
  const isDirty = Object.keys(changes).length > 0;

  // The rule of a series is not touched by accident. A moved event takes its rule along.
  const [isRuleOpen, setIsRuleOpen] = useState(!base?.event.repeat || 'repeat' in changes);
  const [visited, setVisited] = useState<ReadonlySet<string>>(new Set());
  const [refused, setRefused] = useState<Map<string, string>>(new Map());
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isDeciding, setIsDeciding] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [attempt, setAttempt] = useState(1);
  const [isPhraseOpen, setIsPhraseOpen] = useState(false);

  const problems = findProblems(values);
  if (!isRuleOpen)
    for (const field of ['interval', 'until', 'count'] as const) problems.delete(field);
  const errorOf = (field: keyof EventValues) =>
    refused.get(field) ?? (visited.has(field) ? problems.get(field) : undefined);

  function set(changed: Partial<EventValues>) {
    const next = { ...draft, values: { ...values, ...changed } };
    setDraft(next);
    setRefused(new Map());
    saveDraft(name, next); // Survives closing, a reload or a new sign-in.
  }

  /** What an input needs to be connected with a text in the form. */
  const field = (key: Exclude<keyof EventValues, 'weekdays' | 'isAllDay'>) => ({
    name: key,
    value: values[key],
    error: errorOf(key),
    onChange: (event: { target: { value: string } }) => set({ [key]: event.target.value }),
    onBlur: () => setVisited(new Set([...visited, key])),
  });

  function setStart(startDate: string, startTime: string) {
    set({ startDate, startTime, ...followStart(values, startDate, startTime) });
  }

  async function save(from = base) {
    const wrong = [...problems.keys()];
    if (isPhraseOpen) wrong.unshift('startDate');
    setVisited(new Set(wrong));
    if (wrong.length > 0) {
      const first = isPhraseOpen ? 'phrase' : wrong[0];
      document.querySelector<HTMLElement>(`#event-form [name="${first}"]`)?.focus();
      return;
    }
    setFailure(null);
    setIsSaving(true);
    let result = await onSave(from, changes, draft.saveId, setAttempt);
    if (!from && result && 'data' in result && result.data.event) {
      // An earlier try may have made the event before the user typed more.
      const made = { event: result.data.event, item: itemOf(result.data.event) };
      const rest = toEventChanges(values, toEventValues(made.event, made.item));
      if (Object.keys(rest).length > 0) {
        result = await onSave(made, rest, crypto.randomUUID(), setAttempt);
      }
    }
    setIsSaving(false);
    setAttempt(1);
    if (!result) return;
    if ('failure' in result) {
      const { failure: problem } = result;
      setFailure(problem);
      setIsDeciding(problem.conflict !== undefined);
      setRefused(
        new Map(problem.fields.map((one) => [FIELDS[one.field] ?? one.field, one.message])),
      );
      return;
    }
    clearDraft(name);
    onSaved(result.data, changes);
  }

  function discard() {
    clearDraft(name);
    onClose();
  }

  // Tells early if the new time clashes. The user can still save.
  const times = JSON.stringify([changes.start, changes.end, !base && changes.repeat]);
  const settled = useSettled(times, 500);
  const canCheck = canSave && problems.size === (problems.has('title') ? 1 : 0) && !!changes.start;
  const [clashes, setClashes] = useState<Outcome['clashes']>([]);
  useEffect(() => {
    if (!canCheck || times !== settled) return;
    let isCurrent = true;
    const { start, end, repeat } = changes;
    const wanted = base ? { start, end } : { title: 'New event', start, end, repeat };
    void onPreview(base, wanted).then((outcome) => {
      if (isCurrent) setClashes(outcome?.clashes ?? []);
    });
    return () => {
      isCurrent = false;
    };
    // The times stand for the changes, which are new objects each time.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled, times, canCheck]);

  const conflict = failure?.conflict;
  const zone = localZone();
  const instant = values.isAllDay
    ? null
    : toInstant(values.startDate, values.startTime, values.zone);
  const start: Due | null = instant && { at: instant, zone: values.zone };
  const zones = [...new Set([values.zone, values.endZone || values.zone, ...ZONES])]
    .sort()
    .map((value) => ({ value, label: value.replace(/[^/]+$/, placeOf(value)) }));
  const projectOptions = [
    { value: '', label: 'No project' },
    ...projects.map(({ id, title }) => ({ value: id, label: title })),
  ];
  if (values.project_id && !projects.some(({ id }) => id === values.project_id)) {
    projectOptions.push({ value: values.project_id, label: 'A project in the trash' });
  }

  return (
    <form
      id="event-form"
      className={styles.form}
      noValidate
      onSubmit={(event: SyntheticEvent) => {
        event.preventDefault();
        if (canSave && !isSaving && (isDirty || isPhraseOpen)) void save();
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
        <>
          <Notice tone="warning" icon="refresh-cw" title={failure.title}>
            Nothing is saved until you choose.
          </Notice>
          <Button variant="secondary" onClick={() => setIsDeciding(true)}>
            Choose what to keep
          </Button>
          {isDeciding && (
            <ConflictDialog
              conflict={{ ...conflict, combined: null }}
              projects={new Map(projects.map(({ id, title }) => [id, title]))}
              onChoose={(choice) => {
                if (choice === 'theirs' || !base) return discard();
                // Only the changed fields are sent, so the rest stays as it was saved elsewhere.
                const newest = { ...base.event, version: conflict.theirs.version };
                setIsDeciding(false);
                void save({ ...base, event: newest });
              }}
              onClose={() => setIsDeciding(false)}
            />
          )}
        </>
      )}
      <FormField label="Title" required autoComplete="off" data-autofocus {...field('title')} />
      <PhraseBox
        isRequired={isPhraseOpen && visited.has('startDate')}
        onRead={onRead}
        onOpen={setIsPhraseOpen}
        onUse={({ start: from, end: to, repeat, title }) => {
          const found = toTimes(from, to);
          if (repeat) setIsRuleOpen(true);
          set({
            ...found,
            ...(repeat && toRule(repeat, found.startDate)),
            ...(!values.title && title && { title }),
          });
        }}
      />
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={values.isAllDay}
          onChange={(event) => set({ isAllDay: event.target.checked })}
        />
        All day
      </label>
      <div className={styles.pair}>
        <FormField
          label="Starts on"
          type="date"
          {...field('startDate')}
          onChange={(event) => setStart(event.target.value, values.startTime)}
        />
        {!values.isAllDay && (
          <FormField
            label="Starts at"
            type="time"
            {...field('startTime')}
            onChange={(event) => setStart(values.startDate, event.target.value)}
          />
        )}
        <FormField label="Ends on" type="date" {...field('endDate')} />
        {!values.isAllDay && <FormField label="Ends at" type="time" {...field('endTime')} />}
      </div>
      {!values.isAllDay && (
        <div className={styles.pair}>
          <Choice
            label="Time zone"
            {...field('zone')}
            options={zones}
            help={
              start && isElsewhere(start, zone)
                ? `${showMoment(start, zone)} for you (${placeOf(zone)})`
                : undefined
            }
          />
          <Choice
            label="Ends in"
            {...field('endZone')}
            options={[{ value: '', label: 'The same zone' }, ...zones]}
          />
        </div>
      )}
      {isRuleOpen ? (
        <RuleFields values={values} field={field} set={set} />
      ) : (
        base?.event.repeat && (
          <div className={styles.rule}>
            <p>
              <Icon name="repeat" /> {showRepeat(base.event, base.event.repeat)}
            </p>
            <Button variant="secondary" onClick={() => setIsRuleOpen(true)}>
              Change the repeat
            </Button>
          </div>
        )
      )}
      <div role="status">
        {clashes.length > 0 && canCheck && changes.start && (
          <p className={styles.clash}>
            <Icon name="triangle-alert" /> Clashes with {describeClashes(clashes, zone)}. You can
            still save.
          </p>
        )}
      </div>
      <FormField label="Place" autoComplete="off" {...field('location')} />
      <FormField
        label="People"
        autoComplete="off"
        help="Separate names with commas"
        {...field('people')}
      />
      <Choice label="Project" {...field('project_id')} options={projectOptions} />
      <FormField label="Notes" error={errorOf('notes')}>
        {(control) => {
          const { name: key, value, onChange, onBlur } = field('notes');
          const input = { name: key, value, onChange, onBlur };
          return <textarea {...control} {...input} rows={3} className={styles.notes} />;
        }}
      </FormField>
      <p role="status" className={styles.note}>
        {isSaving && attempt > 1 && `Retrying ${attempt} of ${TRIES}. Nothing is saved twice.`}
        {!isSaving && !canSave && 'The backend cannot be reached. Your text is kept here.'}
      </p>
      <div className={styles.actions}>
        <Button variant="secondary" onClick={discard}>
          Cancel
        </Button>
        <Button type="submit" disabled={!canSave || (!isDirty && !isPhraseOpen)} loading={isSaving}>
          {isSaving ? 'Saving…' : 'Save event'}
        </Button>
      </div>
    </form>
  );
}

/** The first time of an event, as the calendar would show it. */
const itemOf = (event: CalendarEvent): CalendarItem => ({
  ...event,
  event_id: event.id,
  day: typeof event.start === 'string' ? event.start : event.start.at.slice(0, 10),
  exception: null,
  clashes: [],
});

export function describeClashes(clashes: Outcome['clashes'], zone: string): string {
  const [first] = clashes;
  if (!first) return '';
  const more = clashes.length > 1 ? ` and ${clashes.length - 1} more` : '';
  return `${first.title} on ${showMoment(first.start, zone)}${more}`;
}

interface ChoiceProps {
  label: string;
  help?: string;
  error?: string;
  name: string;
  value: string;
  options: (string | { value: string; label: string })[];
  onChange: (event: { target: { value: string } }) => void;
}

function Choice({ label, help, error, ...select }: ChoiceProps) {
  return (
    <FormField label={label} help={help} error={error}>
      {(control) => <Select {...control} {...select} />}
    </FormField>
  );
}

interface PhraseBoxProps {
  /** The user tried to save without saying whether the words were understood. */
  isRequired: boolean;
  onRead: EventFormProps['onRead'];
  onOpen: (isOpen: boolean) => void;
  onUse: (phrase: Phrase) => void;
}

/** A time in words. The user sees how it was understood, and only then is it used. */
function PhraseBox({ isRequired, onRead, onOpen, onUse }: PhraseBoxProps) {
  const [text, setText] = useState('');
  const words = text.trim();
  const settled = useSettled(words, 400);
  const [answer, setAnswer] = useState<{ words: string; phrase?: Phrase; problem?: string }>();
  const current = answer?.words === words ? answer : undefined;
  const zone = localZone();

  useEffect(() => {
    if (!settled) return;
    let isCurrent = true;
    void onRead(settled).then(({ data, error }) => {
      if (!isCurrent) return;
      const failure = error ? toFailure(error) : null;
      const problem = failure && (failure.fields[0]?.message ?? failure.message);
      setAnswer({ words: settled, phrase: data, problem: problem ?? undefined });
    });
    return () => {
      isCurrent = false;
    };
    // The function is a new one each time, but it always does the same.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);

  function type(next: string) {
    setText(next);
    onOpen(next.trim() !== '');
  }

  function use(phrase: Phrase) {
    onUse(phrase);
    type('');
  }

  const phrase = current?.phrase;
  return (
    <div className={styles.phrase}>
      <FormField
        label="When (type it in words)"
        name="phrase"
        autoComplete="off"
        maxLength={200}
        placeholder="every Wednesday 3pm"
        value={text}
        error={isRequired ? 'Choose “Looks right”, or clear this box' : undefined}
        onChange={(event) => type(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== 'Enter' || event.nativeEvent.isComposing || !words) return;
          event.preventDefault(); // Enter uses the time. It does not save yet.
          if (phrase) use(phrase);
        }}
      />
      <div role="status">
        {words && !current && <p className={styles.note}>Reading…</p>}
        {current?.problem && <p className={styles.note}>{current.problem}</p>}
        {phrase && (
          <p className={styles.understood}>
            Understood as: <strong>{describePhrase(phrase, zone)}</strong>
            {phrase.note && <span> {phrase.note}</span>}
          </p>
        )}
      </div>
      {phrase && (
        <div className={styles.actions}>
          {phrase.other && (
            <Button
              variant="secondary"
              onClick={() => phrase.other && use({ ...phrase, ...phrase.other })}
            >
              No, {showTimes(phrase.other, zone)}
            </Button>
          )}
          <Button variant="secondary" icon="check" onClick={() => use(phrase)}>
            Looks right
          </Button>
        </div>
      )}
    </div>
  );
}

function describePhrase(phrase: Phrase, zone: string): string {
  const rule = phrase.repeat && showRepeat(phrase, phrase.repeat);
  const times = showTimes(phrase, zone);
  return [phrase.title && `“${phrase.title}”`, rule, rule ? `starting ${times}` : times]
    .filter(Boolean)
    .join(', ');
}

interface RuleFieldsProps {
  values: EventValues;
  field: (key: 'every' | 'interval' | 'ends' | 'until' | 'count' | 'monthly') => {
    name: string;
    value: string;
    error: string | undefined;
    onChange: (event: { target: { value: string } }) => void;
    onBlur: () => void;
  };
  set: (changed: Partial<EventValues>) => void;
}

/** How an event repeats and when that ends. */
function RuleFields({ values, field, set }: RuleFieldsProps) {
  const { every, startDate, interval, weekdays } = values;
  const own = startDate ? WEEKDAYS[(weekdayOf(startDate) + 6) % 7] : undefined;
  const rule = findProblems(values).size === 0 || startDate ? toRepeat(values) : null;
  const weekday = startDate && showDay(startDate, { weekday: 'long' });
  const { nth, isLast } = startDate ? weeksOf(startDate) : { nth: null, isLast: false };
  const date = Number(startDate.slice(8));
  return (
    <fieldset className={styles.repeat}>
      <legend className="visually-hidden">Repeat</legend>
      <Choice
        label="Repeat"
        {...field('every')}
        options={[
          { value: '', label: 'Does not repeat' },
          { value: 'day', label: 'By day' },
          { value: 'week', label: 'By week' },
          { value: 'month', label: 'By month' },
          { value: 'year', label: 'By year' },
        ]}
      />
      {every && (
        <>
          <div className={styles.pair}>
            <FormField
              label={`${UNITS[every]} apart`}
              type="number"
              min={1}
              max={999}
              {...field('interval')}
            />
            <Choice
              label="Ends"
              {...field('ends')}
              options={[
                { value: 'never', label: 'Never' },
                { value: 'day', label: 'On a day' },
                { value: 'count', label: 'After some times' },
              ]}
            />
          </div>
          {values.ends === 'day' && <FormField label="Last day" type="date" {...field('until')} />}
          {values.ends === 'count' && (
            <FormField
              label="How many times?"
              type="number"
              min={1}
              max={9999}
              {...field('count')}
            />
          )}
          {every === 'week' && (
            <div role="group" aria-label="Weekdays" className={styles.weekdays}>
              {WEEKDAYS.map((name, index) => {
                const label = addDays('2026-01-05', index); // A Monday
                return (
                  <label key={name}>
                    <input
                      type="checkbox"
                      checked={name === own || weekdays.includes(name)}
                      disabled={name === own} // The event starts on this one.
                      onChange={(event) =>
                        set({
                          weekdays: event.target.checked
                            ? [...weekdays, name]
                            : weekdays.filter((other) => other !== name),
                        })
                      }
                    />
                    <span aria-hidden="true">{showDay(label, { weekday: 'short' })}</span>
                    <span className="visually-hidden">{showDay(label, { weekday: 'long' })}</span>
                  </label>
                );
              })}
            </div>
          )}
          {every === 'month' && startDate && (
            <Choice
              label="On"
              {...field('monthly')}
              value={monthlyOf(values)}
              options={[
                { value: 'day', label: `Day ${date}` },
                ...(nth
                  ? [
                      {
                        value: 'nth',
                        label: `The ${['first', 'second', 'third', 'fourth'][nth - 1]} ${weekday}`,
                      },
                    ]
                  : []),
                ...(isLast ? [{ value: 'last', label: `The last ${weekday}` }] : []),
              ]}
            />
          )}
          {rule && Number(interval) > 0 && (
            <p className={styles.note}>
              {showRepeat({ start: startDate }, rule)}.
              {every === 'month' &&
                monthlyOf(values) === 'day' &&
                date > 28 &&
                ` Months without a day ${date} are left out.`}
              {every === 'year' && startDate.endsWith('02-29') && ' Only in leap years.'}
            </p>
          )}
        </>
      )}
    </fieldset>
  );
}
