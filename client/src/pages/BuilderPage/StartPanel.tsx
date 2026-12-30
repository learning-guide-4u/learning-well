import { useState } from 'react';
import { useGetFoldersQuery } from '@/api/lumiApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import { FormField } from '@/components/molecules/FormField/FormField';
import type { Repeat, Weekday } from '@/types/api';
import type {
  FlowCheck,
  FlowItem,
  FlowProblem,
  Trigger,
  TriggerKind,
  Workflow,
} from '@/types/workflows';
import { toInstant, wallClock } from '@/utils/dates';
import { clockOf, RULES } from '@/utils/work';
import { newTrigger, TRIGGER_KINDS } from '@/utils/workflows';
import { NumberField } from './Fields';
import styles from './BuilderPage.module.scss';

const KINDS = Object.keys(TRIGGER_KINDS) as TriggerKind[];
const DAYS: Record<Weekday, string> = {
  mon: 'Mon',
  tue: 'Tue',
  wed: 'Wed',
  thu: 'Thu',
  fri: 'Fri',
  sat: 'Sat',
  sun: 'Sun',
};
const DAY_NAMES = Object.keys(DAYS) as Weekday[];
const EVERY = [
  { value: '', label: 'Only once' },
  { value: 'day', label: 'Every day' },
  { value: 'week', label: 'Every week' },
  { value: 'month', label: 'Every month' },
  { value: 'year', label: 'Every year' },
];

type Change = (to: (now: Workflow) => Workflow, group: string) => void;

interface StartPanelProps {
  workflow: Workflow;
  others: FlowItem[];
  /** What Lumi says about each trigger. */
  triggers: FlowCheck['triggers'];
  problems: FlowProblem[];
  onChange: Change;
}

/** What starts the workflow, and with which values. */
export function StartPanel(props: StartPanelProps) {
  const { workflow, others, triggers, problems, onChange } = props;
  const setTriggers = (work: (all: Trigger[]) => Trigger[], group = '') =>
    onChange((now) => ({ ...now, triggers: work(now.triggers) }), group);
  return (
    <>
      <h3>What starts it</h3>
      {workflow.triggers.length === 0 && <p>Only you, by hand. Add something that starts it:</p>}
      {workflow.triggers.map((trigger) => (
        <TriggerFields
          key={trigger.id}
          trigger={trigger}
          text={triggers.find(({ id }) => id === trigger.id)?.text ?? ''}
          others={others}
          problems={problems.filter(({ step }) => step === trigger.id)}
          onChange={(changes, group = '') =>
            setTriggers(
              (all) => all.map((one) => (one.id === trigger.id ? { ...one, ...changes } : one)),
              group && `${trigger.id} ${group}`,
            )
          }
          onRemove={() => setTriggers((all) => all.filter(({ id }) => id !== trigger.id))}
        />
      ))}
      <Select
        aria-label="Add a trigger"
        value=""
        disabled={workflow.triggers.length >= 20}
        options={[
          { value: '', label: 'Add a trigger…' },
          ...KINDS.map((kind) => ({ value: kind, label: TRIGGER_KINDS[kind].label })),
        ]}
        onChange={({ target }) => {
          const trigger = newTrigger(target.value as TriggerKind);
          setTriggers((all) => [...all, trigger]);
        }}
      />
      <Variables workflow={workflow} onChange={onChange} />
    </>
  );
}

interface TriggerFieldsProps {
  trigger: Trigger;
  text: string;
  others: FlowItem[];
  problems: FlowProblem[];
  onChange: (changes: Partial<Trigger>, group?: string) => void;
  onRemove: () => void;
}

function TriggerFields(props: TriggerFieldsProps) {
  const { trigger, text, others, problems, onChange, onRemove } = props;
  const { data: folders = [] } = useGetFoldersQuery();
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  const { id, kind } = trigger;
  const { label, icon } = TRIGGER_KINDS[kind];
  return (
    <fieldset className={styles.trigger}>
      <legend>
        <Icon name={icon} size={14} /> {label}
      </legend>
      {text && <p role="status">{text}</p>}
      {kind === 'time' && <TimeFields {...props} />}
      {(kind === 'file' || kind === 'inbox') && (
        <>
          <FormField
            label={kind === 'file' ? 'Folder or file' : 'Folder that is watched'}
            name="folder"
            isPath
            autoComplete="off"
            list={`folders-${id}`}
            value={trigger.folder}
            error={errorOf('folder')}
            help="It must be inside a folder that Lumi may read."
            onChange={({ target }) => onChange({ folder: target.value }, 'folder')}
          />
          <datalist id={`folders-${id}`}>
            {folders.map(({ path }) => (
              <option key={path} value={path} />
            ))}
          </datalist>
          <FormField
            label="Only names like"
            name="pattern"
            autoComplete="off"
            maxLength={100}
            value={trigger.pattern}
            help="* means every file. Such as *.pdf"
            onChange={({ target }) => onChange({ pattern: target.value }, 'pattern')}
          />
        </>
      )}
      {kind === 'event' && (
        <>
          <FormField label="When an event">
            {(control) => (
              <Select
                {...control}
                value={trigger.when}
                options={[
                  { value: 'starts', label: 'starts' },
                  { value: 'ends', label: 'ends' },
                  { value: 'added', label: 'is added to the calendar' },
                ]}
                onChange={({ target }) => onChange({ when: target.value as Trigger['when'] })}
              />
            )}
          </FormField>
          {trigger.when !== 'added' && (
            <NumberField
              label="So many minutes before"
              name="before"
              min={0}
              max={1440}
              value={trigger.before}
              onChange={(before) => onChange({ before }, 'before')}
            />
          )}
          <FormField
            label="Only with these words in the title"
            name="words"
            maxLength={200}
            autoComplete="off"
            placeholder="All events"
            value={trigger.words}
            onChange={({ target }) => onChange({ words: target.value }, 'words')}
          />
        </>
      )}
      {kind === 'workflow' && (
        <>
          <FormField label="After this workflow" error={errorOf('workflow')}>
            {(control) => (
              <Select
                {...control}
                name="workflow"
                value={trigger.workflow ?? ''}
                options={[
                  { value: '', label: 'Choose a workflow' },
                  ...others.map((item) => ({ value: item.id, label: item.title })),
                ]}
                onChange={({ target }) => onChange({ workflow: target.value || null })}
              />
            )}
          </FormField>
          <FormField label="If it">
            {(control) => (
              <Select
                {...control}
                value={trigger.result}
                options={[
                  { value: 'done', label: 'is done' },
                  { value: 'failed', label: 'has failed' },
                  { value: 'any', label: 'has ended, however' },
                ]}
                onChange={({ target }) => onChange({ result: target.value as Trigger['result'] })}
              />
            )}
          </FormField>
        </>
      )}
      <div className={styles.row}>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={trigger.is_on}
            onChange={({ target }) => onChange({ is_on: target.checked })}
          />
          On
        </label>
        <Button variant="ghost" icon="trash-2" onClick={onRemove}>
          Remove
        </Button>
      </div>
    </fieldset>
  );
}

const once: Omit<Repeat, 'every'> = {
  interval: 1,
  weekdays: [],
  week_of_month: null,
  until: null,
  count: null,
};

function TimeFields({ trigger, problems, onChange }: TriggerFieldsProps) {
  const { start, repeat, missed } = trigger;
  if (!start) return null;
  const { zone } = start;
  const day = wallClock(Date.parse(start.at), zone).slice(0, 10);
  const time = clockOf(start);
  const weekday = DAY_NAMES[(new Date(`${day}T00:00Z`).getUTCDay() + 6) % 7] as Weekday;
  const move = (toDay: string, toTime: string) => {
    // A box that is half filled in has no value yet.
    const at = toDay && toTime ? toInstant(toDay, toTime, zone) : null;
    if (at) onChange({ start: { at, zone } }, 'start');
  };
  const isWeekly = repeat?.every === 'week';
  const chosen = isWeekly ? (repeat.weekdays.length ? repeat.weekdays : [weekday]) : [];
  return (
    <>
      <FormField label="Repeat">
        {(control) => (
          <Select
            {...control}
            value={repeat?.every ?? ''}
            options={EVERY}
            onChange={({ target }) => {
              const every = target.value as Repeat['every'] | '';
              const weekdays = every === 'week' ? [weekday] : [];
              onChange({ repeat: every ? { ...once, every, weekdays } : null });
            }}
          />
        )}
      </FormField>
      {isWeekly && (
        <div className={styles.days} role="group" aria-label="On these days">
          {DAY_NAMES.map((name) => (
            <label key={name}>
              <input
                type="checkbox"
                checked={chosen.includes(name)}
                onChange={({ target }) => {
                  const weekdays = DAY_NAMES.filter((one) =>
                    one === name ? target.checked : chosen.includes(one),
                  );
                  // One day has to stay.
                  if (weekdays.length) onChange({ repeat: { ...repeat, weekdays } });
                }}
              />
              {DAYS[name]}
            </label>
          ))}
        </div>
      )}
      <div className={styles.pair}>
        <FormField
          label="At"
          type="time"
          name="start"
          required
          key={`time ${start.at}`}
          defaultValue={time}
          error={problems.find(({ field }) => field === 'start')?.text}
          onBlur={({ target }) => target.value !== time && move(day, target.value)}
        />
        <FormField
          label={repeat ? 'From' : 'On'}
          type="date"
          required
          max="2199-12-31"
          key={`day ${start.at}`}
          defaultValue={day}
          onBlur={({ target }) => target.value !== day && move(target.value, time)}
        />
      </div>
      <FormField label="If Lumi was off at that time">
        {(control) => (
          <Select
            {...control}
            value={missed}
            options={Object.entries(RULES).map(([value, label]) => ({ value, label }))}
            onChange={({ target }) => onChange({ missed: target.value as Trigger['missed'] })}
          />
        )}
      </FormField>
    </>
  );
}

/** The values with which the workflow begins. Another one can be given for a single run. */
function Variables({
  workflow: { variables },
  onChange,
}: {
  workflow: Workflow;
  onChange: Change;
}) {
  const [name, setName] = useState('');
  const names = Object.keys(variables);
  const canAdd = /^[A-Za-z_]\w{0,39}$/.test(name) && !names.includes(name) && names.length < 30;
  const add = () => {
    if (!canAdd) return;
    onChange((now) => ({ ...now, variables: { ...now.variables, [name]: '' } }), '');
    setName('');
  };
  return (
    <>
      <h3>What it knows at the start</h3>
      <p>Values that you use in several steps, such as team or city.</p>
      {names.map((one) => (
        <div key={one} className={styles.variable}>
          <FormField
            label={one}
            autoComplete="off"
            value={variables[one]}
            onChange={({ target }) =>
              onChange(
                (now) => ({ ...now, variables: { ...now.variables, [one]: target.value } }),
                `variable ${one}`,
              )
            }
          />
          <Button
            variant="ghost"
            icon="trash-2"
            aria-label={`Remove ${one}`}
            onClick={() =>
              onChange((now) => {
                const rest = Object.entries(now.variables).filter(([other]) => other !== one);
                return { ...now, variables: Object.fromEntries(rest) };
              }, '')
            }
          />
        </div>
      ))}
      <div className={styles.variable}>
        <TextInput
          aria-label="Name of a new variable"
          placeholder="Name of a new one"
          maxLength={40}
          autoComplete="off"
          value={name}
          onChange={({ target }) => setName(target.value.replace(/[^A-Za-z0-9_]/g, '_'))}
          onKeyDown={(event) => {
            if (event.key === 'Enter') add();
          }}
        />
        <Button variant="secondary" icon="plus" disabled={!canAdd} onClick={add}>
          Add
        </Button>
      </div>
    </>
  );
}
