import { useGetVersionsQuery } from '@/api/lumiApi';
import { useGetWorkflowQuery } from '@/api/workflowsApi';
import { Select } from '@/components/atoms/Select/Select';
import { FormField } from '@/components/molecules/FormField/FormField';
import type {
  ActionStep,
  ApprovalStep,
  CallStep,
  ConditionStep,
  FlowItem,
  FlowOptions,
  FlowProblem,
  LoopStep,
  Step,
  Test,
} from '@/types/workflows';
import { NameField, NumberField, ValueField } from './Fields';

/** Fields that hold a longer text. */
const LONG = ['text', 'notes'];

interface PanelProps<T extends Step = Step> {
  step: T;
  options: FlowOptions;
  /** The other workflows, which can be called. */
  others: FlowItem[];
  /** The variables that have a value here. */
  names: string[];
  problems: FlowProblem[];
  /** The group makes that typing in one field is undone in one go. */
  onChange: (changes: Partial<T>, group: string) => void;
}

/** The fields of a step. */
export function StepPanel(props: PanelProps) {
  const { step, options, names, problems, onChange } = props;
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  // The kind of a step never changes, so the changes of its own fields fit.
  const change = onChange as (changes: object, group: string) => void;
  const saveAs = 'save_as' in step && (
    <NameField
      label="Keep the result as"
      name="save_as"
      value={step.save_as}
      error={errorOf('save_as')}
      help={
        step.save_as
          ? `Later steps can use it as {{${step.save_as}}}.`
          : 'A name, such as summary. Then later steps can use it.'
      }
      onChange={(value) => change({ save_as: value }, 'save_as')}
    />
  );

  return (
    <>
      {step.kind === 'assistant' && (
        <>
          <FormField label="Assistant" error={errorOf('assistant')}>
            {(control) => (
              <Select
                {...control}
                name="assistant"
                value={step.assistant}
                options={withOwn(options.assistants, step.assistant)}
                onChange={({ target }) => change({ assistant: target.value }, '')}
              />
            )}
          </FormField>
          <ValueField
            label="What should it do?"
            name="ask"
            rows={4}
            placeholder="Summarise my week in five sentences"
            value={step.ask}
            names={names}
            error={errorOf('ask')}
            onChange={(ask) => change({ ask }, 'ask')}
          />
        </>
      )}
      {step.kind === 'action' && <ActionFields {...props} step={step} onChange={change} />}
      {step.kind === 'condition' && (
        <>
          <CompareFields {...props} step={step} label="If" onChange={change} />
          <p>If it is so, the steps on the left run. Otherwise, those on the right.</p>
        </>
      )}
      {step.kind === 'loop' && <LoopFields {...props} step={step} onChange={change} />}
      {step.kind === 'variable' && (
        <>
          <NameField
            label="Name"
            name="name"
            value={step.name}
            error={errorOf('name') ?? errorOf('save_as')}
            help={step.name ? `Use it as {{${step.name}}}.` : 'Such as team'}
            onChange={(name) => change({ name }, 'name')}
          />
          <ValueField
            label="Value"
            name="value"
            rows={3}
            value={step.value}
            names={names}
            help="For a list, write one item in each line."
            error={errorOf('value')}
            onChange={(value) => change({ value }, 'value')}
          />
        </>
      )}
      {step.kind === 'workflow' && <CallFields {...props} step={step} onChange={change} />}
      {step.kind === 'approval' && <ApprovalFields {...props} step={step} onChange={change} />}
      {step.kind === 'parallel' && (
        <p>
          The steps in here do not wait for each other. So none of them can use what another one
          makes. Add at least two.
        </p>
      )}
      {saveAs}
      <FormField
        label="Name of the step"
        name="title"
        maxLength={100}
        autoComplete="off"
        placeholder="Lumi describes it by itself"
        value={step.title}
        onChange={({ target }) => change({ title: target.value }, 'title')}
      />
      <FormField label="If this step fails">
        {(control) => (
          <Select
            {...control}
            name="if_fails"
            value={step.if_fails}
            options={[
              { value: 'stop', label: 'Stop the workflow' },
              { value: 'go_on', label: 'Go on with the next step' },
            ]}
            onChange={({ target }) => change({ if_fails: target.value }, '')}
          />
        )}
      </FormField>
    </>
  );
}

const toOptions = (names: Record<string, string>) =>
  Object.entries(names).map(([value, label]) => ({ value, label }));

/** The choice also shows a value that is not there any more, so that it does not change silently. */
const withOwn = (names: Record<string, string>, own: string) => [
  ...(own in names ? [] : [{ value: own, label: 'Not there any more' }]),
  ...toOptions(names),
];

function ActionFields({ step, options, names, problems, onChange }: PanelProps<ActionStep>) {
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  const action = options.actions.find(({ name }) => name === step.do);
  const tool = options.tools.find(({ name }) => name === step.tool);
  const isTool = step.do === 'use_tool';
  const fields = isTool
    ? (tool?.fields.map((name) => ({
        name,
        label: name,
        is_needed: tool.needed.includes(name),
        hint: '',
      })) ?? [])
    : (action?.fields ?? []);
  return (
    <>
      <FormField label="What to do" error={errorOf('do')}>
        {(control) => (
          <Select
            {...control}
            name="do"
            value={step.do}
            options={options.actions.map(({ name, title }) => ({ value: name, label: title }))}
            onChange={({ target }) => {
              // What the new action does not know would only confuse.
              const kept = options.actions.find(({ name }) => name === target.value)?.fields ?? [];
              const values = Object.fromEntries(
                kept.flatMap(({ name }) => (step.values[name] ? [[name, step.values[name]]] : [])),
              );
              onChange({ do: target.value, tool: '', values }, '');
            }}
          />
        )}
      </FormField>
      {isTool && (
        <FormField
          label="Tool"
          error={errorOf('tool')}
          help={options.tools.length ? undefined : 'Add one on the screen “Assistants & tools”.'}
        >
          {(control) => (
            <Select
              {...control}
              name="tool"
              value={step.tool}
              options={[
                { value: '', label: 'Choose a tool' },
                ...withOwn(
                  Object.fromEntries(options.tools.map(({ name, title }) => [name, title])),
                  step.tool,
                ).filter(({ value }) => value),
              ]}
              onChange={({ target }) => onChange({ tool: target.value, values: {} }, '')}
            />
          )}
        </FormField>
      )}
      {fields.map(({ name, label, is_needed: isNeeded, hint }) => (
        <ValueField
          key={name}
          label={isNeeded ? label : `${label} (optional)`}
          name={name}
          rows={LONG.includes(name) ? 4 : 1}
          value={step.values[name] ?? ''}
          names={names}
          help={hint || undefined}
          error={errorOf(name)}
          onChange={(value) =>
            onChange({ values: { ...step.values, [name]: value } }, `values.${name}`)
          }
        />
      ))}
      {action?.gives && <p>Its result is {action.gives}.</p>}
    </>
  );
}

type Compared = Pick<ConditionStep, 'left' | 'test' | 'right'>;

interface CompareFieldsProps extends Omit<PanelProps, 'step' | 'onChange'> {
  label: string;
  step: Compared;
  onChange: (changes: Partial<Compared>, group: string) => void;
}

function CompareFields(props: CompareFieldsProps) {
  const { step, options, names, problems, label, onChange } = props;
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  return (
    <>
      <ValueField
        label={label}
        name="left"
        placeholder="{{summary}}"
        value={step.left}
        names={names}
        error={errorOf('left')}
        onChange={(left) => onChange({ left }, 'left')}
      />
      <FormField label="Test">
        {(control) => (
          <Select
            {...control}
            name="test"
            value={step.test}
            options={toOptions(options.tests)}
            onChange={({ target }) => onChange({ test: target.value as Test }, '')}
          />
        )}
      </FormField>
      {step.test !== 'is_empty' && step.test !== 'not_empty' && (
        <ValueField
          label="Compared with"
          name="right"
          value={step.right}
          names={names}
          error={errorOf('right')}
          onChange={(right) => onChange({ right }, 'right')}
        />
      )}
    </>
  );
}

function LoopFields(props: PanelProps<LoopStep>) {
  const { step, names, problems, onChange } = props;
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  return (
    <>
      <FormField label="Repeat the steps inside" error={errorOf('steps')}>
        {(control) => (
          <Select
            {...control}
            name="how"
            value={step.how}
            options={[
              { value: 'each', label: 'For each item of a list' },
              { value: 'until', label: 'Until something is so' },
            ]}
            onChange={({ target }) => onChange({ how: target.value as LoopStep['how'] }, '')}
          />
        )}
      </FormField>
      {step.how === 'each' ? (
        <>
          <ValueField
            label="The list"
            name="over"
            placeholder="{{tasks}}"
            value={step.over}
            names={names}
            help="Of a text, each line is an item."
            error={errorOf('over')}
            onChange={(over) => onChange({ over }, 'over')}
          />
          <NameField
            label="Call each item"
            name="item"
            value={step.item}
            error={errorOf('item')}
            help={step.item ? `The steps inside can use it as {{${step.item}}}.` : undefined}
            onChange={(item) => onChange({ item }, 'item')}
          />
        </>
      ) : (
        <CompareFields {...props} label="Until" />
      )}
      <NumberField
        label="At most so many times"
        name="most"
        min={1}
        max={100}
        value={step.most}
        onChange={(most) => onChange({ most }, 'most')}
      />
    </>
  );
}

function CallFields({ step, others, names, problems, onChange }: PanelProps<CallStep>) {
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  const skip = !step.workflow;
  const { currentData: other } = useGetWorkflowQuery(step.workflow ?? '', { skip });
  const { currentData: versions = [] } = useGetVersionsQuery(
    { id: step.workflow ?? '', everySave: true },
    { skip },
  );
  return (
    <>
      <FormField label="Workflow" error={errorOf('workflow')}>
        {(control) => (
          <Select
            {...control}
            name="workflow"
            value={step.workflow ?? ''}
            options={[
              { value: '', label: 'Choose a workflow' },
              ...others.map(({ id, title }) => ({ value: id, label: title })),
            ]}
            onChange={({ target }) =>
              onChange({ workflow: target.value || null, version: null, values: {} }, '')
            }
          />
        )}
      </FormField>
      {step.workflow && (
        <FormField
          label="Version"
          help="A fixed version stays as it is, whatever you change there."
        >
          {(control) => (
            <Select
              {...control}
              name="version"
              value={step.version ?? ''}
              options={[
                { value: '', label: 'Always the newest' },
                ...versions.map(({ number, remark }) => ({
                  value: String(number),
                  label: `v${number}${remark ? ` · ${remark}` : ''}`,
                })),
              ]}
              onChange={({ target }) =>
                onChange({ version: target.value ? Number(target.value) : null }, '')
              }
            />
          )}
        </FormField>
      )}
      {Object.entries(other?.variables ?? {}).map(([name, usual]) => (
        <ValueField
          key={name}
          label={`Its variable ${name}`}
          name="values"
          placeholder={usual}
          value={step.values[name] ?? ''}
          names={names}
          onChange={(value) => {
            // An empty one means that the usual value counts.
            const all = Object.entries({ ...step.values, [name]: value });
            const values = Object.fromEntries(all.filter(([, one]) => one));
            onChange({ values }, `values.${name}`);
          }}
        />
      ))}
    </>
  );
}

function ApprovalFields({ step, names, problems, onChange }: PanelProps<ApprovalStep>) {
  const errorOf = (field: string) => problems.find((problem) => problem.field === field)?.text;
  return (
    <>
      <ValueField
        label="Question to you"
        name="text"
        rows={3}
        value={step.text}
        names={names}
        error={errorOf('text')}
        onChange={(text) => onChange({ text }, 'text')}
      />
      <p>A yes also covers the step right after this one, so you are not asked twice.</p>
      <NumberField
        label="Wait for your answer (minutes)"
        name="minutes"
        min={1}
        max={10_080}
        value={step.minutes}
        onChange={(minutes) => onChange({ minutes }, 'minutes')}
      />
      <NumberField
        label="Ring after so many minutes"
        name="remind"
        min={0}
        max={10_080}
        value={step.remind}
        help="0 means that it does not ring."
        error={errorOf('remind')}
        onChange={(remind) => onChange({ remind }, 'remind')}
      />
      <FormField
        label="Without an answer in time"
        help="A no never goes on: it stops, or leaves out the next step."
      >
        {(control) => (
          <Select
            {...control}
            name="then"
            value={step.then}
            options={[
              { value: 'stop', label: 'Stop the workflow' },
              { value: 'skip', label: 'Leave out the next step' },
              { value: 'go_on', label: 'Go on' },
            ]}
            onChange={({ target }) => onChange({ then: target.value as ApprovalStep['then'] }, '')}
          />
        )}
      </FormField>
    </>
  );
}
