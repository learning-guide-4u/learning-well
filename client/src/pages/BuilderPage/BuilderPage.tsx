import { useEffect, useMemo, useReducer, useRef, useState, type SyntheticEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useCreateRecordMutation, useUpdateRecordMutation } from '@/api/lumiApi';
import {
  useCheckWorkflowQuery,
  useDescribeWorkflowMutation,
  useGetFlowOptionsQuery,
  useGetWorkflowQuery,
  useGetWorkflowsQuery,
} from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { FlowRunView } from '@/components/organisms/FlowRun/FlowRunView';
import { StartFlow } from '@/components/organisms/FlowRun/StartFlow';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSettled } from '@/hooks/useBrowser';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { FlowOptions, FlowProblem, StepKind, Workflow } from '@/types/workflows';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import {
  branchesOf,
  changeStep,
  contentOf,
  copyStep,
  describeStep,
  findRefused,
  historyReducer,
  insertStep,
  moveStep,
  namesAt,
  NEW_DRAFT,
  newStep,
  newWorkflow,
  nextPlace,
  removeStep,
  startHistory,
  STEP_KINDS,
  walk,
  type Direction,
  type Place,
} from '@/utils/workflows';
import { Canvas, startDrag, type Dropped } from './Canvas';
import { StartPanel } from './StartPanel';
import { StepPanel } from './StepPanel';
import styles from './BuilderPage.module.scss';

const KINDS = Object.keys(STEP_KINDS) as StepKind[];
const NO_OPTIONS: FlowOptions = {
  assistants: {},
  actions: [],
  tools: [],
  tests: {} as FlowOptions['tests'],
};

/** Loads what is edited: a saved workflow, a draft from a sentence, or an empty one. */
export default function BuilderPage() {
  const [address] = useSearchParams();
  const id = address.get('id');
  const { currentData, error, refetch } = useGetWorkflowQuery(id ?? '', {
    skip: !id,
    refetchOnMountOrArgChange: true,
  });
  const [fresh] = useState(() => loadDraft<Workflow>(NEW_DRAFT) ?? newWorkflow());
  if (!id) return <Builder key="new" saved={null} start={fresh} />;
  if (currentData) return <Builder key={id} saved={currentData} start={currentData} />;
  return error ? (
    <NotLoaded title="Could not open this workflow" error={error} onRetry={refetch} />
  ) : (
    <ListSkeleton label="Loading the workflow…" />
  );
}

interface BuilderProps {
  /** Null for one that was never saved. */
  saved: Workflow | null;
  start: Workflow;
}

type Window = 'save' | 'simulate' | 'say' | null;

function Builder({ saved, start }: BuilderProps) {
  const draftName = saved ? `workflow.${saved.id}` : NEW_DRAFT;
  const [history, dispatch] = useReducer(historyReducer, null, () =>
    startHistory((saved && loadDraft<Workflow>(draftName)) || start),
  );
  /** The version that the changes on the screen are based on, and what is in it. */
  const [base, setBase] = useState(() => ({
    version: history.now.version,
    content: saved ? JSON.stringify(contentOf(saved)) : '',
  }));
  const { now: workflow, past, future } = history;
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data: options = NO_OPTIONS } = useGetFlowOptionsQuery();
  const { data: flows = [] } = useGetWorkflowsQuery();
  const others = flows.filter(({ id }) => id !== workflow.id);
  const [selected, setSelected] = useState('start');
  const [marked, setMarked] = useState<Place | null>(null);
  const [open, setOpen] = useState<Window>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [said, setSaid] = useState('');
  const panel = useRef<HTMLElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const toast = useToast();

  const all = useMemo(() => walk(workflow.steps), [workflow.steps]);
  const chosen = all.find(({ step }) => step.id === selected);
  const content = useMemo(() => JSON.stringify(contentOf(workflow)), [workflow]);
  const isChanged = content !== base.content;

  useEffect(() => {
    if (isChanged) saveDraft(draftName, { ...workflow, version: base.version });
    else clearDraft(draftName);
  }, [isChanged, draftName, workflow, base]);

  // The check runs by itself, a moment after the last change.
  const settled = useSettled(workflow, 500);
  const check = useCheckWorkflowQuery(settled, { skip: isOffline });
  const refused = check.error ? toFailure(check.error) : null;
  const problems: FlowProblem[] = refused
    ? refused.fields.length
      ? findRefused(settled, refused.fields)
      : []
    : (check.data?.problems ?? []);
  const blocking = problems.filter(({ is_warning: isWarning }) => !isWarning);

  const names = {
    assistants: options.assistants,
    actions: Object.fromEntries(options.actions.map(({ name, title }) => [name, title])),
    tests: options.tests,
    workflows: Object.fromEntries(flows.map(({ id, title }) => [id, title])),
  };

  const change = (to: (now: Workflow) => Workflow, group = '') =>
    dispatch({ type: 'change', to, group });
  const focusNode = (id: string) =>
    requestAnimationFrame(() =>
      page.current?.querySelector<HTMLElement>(`[data-node="${id}"]`)?.focus(),
    );

  // Where the next step goes: where the user has clicked, or after the chosen step.
  const endPlace: Place = { parent: null, branch: 'steps', index: workflow.steps.length };
  const afterChosen = chosen
    ? { ...chosen.place, index: chosen.place.index + 1 }
    : selected === 'start'
      ? { ...endPlace, index: 0 }
      : endPlace;
  const place = marked ?? afterChosen;

  function select(id: string) {
    setSelected(id);
    setMarked(null);
  }

  function add(kind: StepKind, where = place) {
    const step = newStep(kind);
    change((now) => ({ ...now, steps: insertStep(now.steps, where, step) }));
    select(step.id);
    setSaid(`${STEP_KINDS[kind].label} added`);
    openPanel();
  }

  function move(id: string, to: Place | null) {
    if (!to) {
      setSaid('It cannot go further in this direction');
      return;
    }
    const steps = moveStep(workflow.steps, id, to);
    if (steps === workflow.steps) return;
    change((now) => ({ ...now, steps }));
    const number = walk(steps).find(({ step }) => step.id === id)?.number;
    setSaid(`Moved. It is step ${number} now`);
    focusNode(id);
  }

  function remove(id: string) {
    const at = all.findIndex(({ step }) => step.id === id);
    const next = all[at - 1]?.step.id ?? 'start';
    change((now) => ({ ...now, steps: removeStep(now.steps, id) }));
    select(next);
    setSaid('Removed. Control Z brings it back');
    focusNode(next);
  }

  function copy(id: string) {
    const found = all.find(({ step }) => step.id === id);
    if (!found) return;
    const step = copyStep(found.step);
    const where = { ...found.place, index: found.place.index + 1 };
    change((now) => ({ ...now, steps: insertStep(now.steps, where, step) }));
    select(step.id);
    setSaid('Copied');
    focusNode(step.id);
  }

  function drop(what: Dropped, where: Place) {
    if ('kind' in what) add(what.kind, where);
    else {
      select(what.id);
      move(what.id, where);
    }
  }

  /** Goes to the fields, or to one of them. */
  function openPanel(field = '') {
    requestAnimationFrame(() => {
      const element = panel.current;
      const target =
        (field && element?.querySelector<HTMLElement>(`[name="${CSS.escape(field)}"]`)) ||
        element?.querySelector<HTMLElement>('select, input, textarea');
      target?.focus();
    });
  }

  function show({ step, field }: FlowProblem) {
    const isTrigger = workflow.triggers.some(({ id }) => id === step);
    select(isTrigger || !step ? 'start' : step);
    openPanel(field);
  }

  function goBack(type: 'undo' | 'redo') {
    dispatch({ type });
    setMarked(null);
    setSaid(type === 'undo' ? 'Undone' : 'Done again');
  }

  function checkNow() {
    const [first] = blocking.length ? blocking : problems;
    if (first) show(first);
    else if (check.data && !check.isFetching && settled === workflow) {
      toast({ text: 'No problems found. Simulate it to see what it would do.' });
    } else setSaid('Checking');
  }

  useEffect(() => {
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      if (document.querySelector('dialog[data-modal]')) return;
      const key = event.key.toLowerCase();
      if (key === 's') {
        if (!event.repeat && isChanged) setOpen('save');
      } else if (key === 'z') goBack(event.shiftKey ? 'redo' : 'undo');
      else if (key === 'y') goBack('redo');
      else return;
      event.preventDefault();
    }
    addEventListener('keydown', onKeyDown);
    return () => removeEventListener('keydown', onKeyDown);
  }, [isChanged]);

  const startsWith =
    check.data?.triggers
      .filter(({ is_on: isOn }) => isOn)
      .map(({ text }) => text)
      .join(' · ') || 'Only by hand';
  // Said from the beginning, so that nothing moves when the answer comes.
  const canRun = !check.data
    ? 'checking if it can run'
    : check.data.is_tested
      ? 'simulated, so it can run'
      : 'not simulated yet';

  return (
    <div className={styles.page} ref={page}>
      <header className={styles.top}>
        <div>
          <input
            aria-label="Name of the workflow"
            maxLength={200}
            value={workflow.title}
            onChange={({ target }) =>
              change((now) => ({ ...now, title: target.value }), 'workflow title')
            }
          />
          <p>
            {saved ? `Version ${base.version}` : 'Not saved yet'}
            {isChanged && saved && ' · unsaved changes'}
            {!isChanged && saved && ` · ${canRun}`}
            {saved && (
              <>
                {' · '}
                <Link to={`/workflows/history?id=${saved.id}`}>Versions and history</Link>
              </>
            )}
          </p>
        </div>
        <span>
          <Button
            variant="ghost"
            icon="undo-2"
            aria-label="Undo"
            title="Undo (Ctrl+Z)"
            disabled={!past.length}
            onClick={() => goBack('undo')}
          />
          <Button
            variant="ghost"
            icon="redo-2"
            aria-label="Redo"
            title="Redo (Ctrl+Y)"
            disabled={!future.length}
            onClick={() => goBack('redo')}
          />
        </span>
        <Button
          variant="secondary"
          icon="sparkles"
          disabled={isOffline}
          onClick={() => setOpen('say')}
        >
          Say a change
        </Button>
        <Button variant="secondary" icon="check" disabled={isOffline} onClick={checkNow}>
          Check
        </Button>
        <Button
          variant="secondary"
          icon="eye"
          disabled={isOffline || blocking.length > 0 || !workflow.steps.length}
          onClick={() => setOpen('simulate')}
        >
          Simulate
        </Button>
        <Button disabled={isOffline || !isChanged} onClick={() => setOpen('save')}>
          Save version
        </Button>
      </header>
      {isOffline && (
        <ListNotice icon="wifi-off">
          The backend cannot be reached. You can go on, and save later.
        </ListNotice>
      )}
      <p className="visually-hidden" role="status">
        {said}
      </p>

      <div className={styles.work}>
        <Canvas
          steps={workflow.steps}
          startsWith={startsWith}
          describe={(step) => describeStep(step, names)}
          problems={problems}
          selected={selected}
          place={place}
          onSelect={select}
          onOpen={openPanel}
          onPlace={(where) => {
            setMarked(where);
            page.current?.querySelector<HTMLElement>('[data-palette] button')?.focus();
          }}
          onDrop={drop}
          onMove={(id, direction: Direction) => move(id, nextPlace(workflow.steps, id, direction))}
          onRemove={remove}
          onCopy={copy}
        />

        <aside className={styles.side} aria-label="Details">
          <Palette
            place={place}
            places={[
              { place: { ...endPlace, index: 0 }, label: 'At the start' },
              ...all.flatMap(({ step, number, place: own }) => [
                ...branchesOf(step).map(([branch, list]) => ({
                  place: { parent: step.id, branch, index: list.length },
                  label: `Inside step ${number}${step.kind === 'condition' ? (branch === 'then' ? ', if yes' : ', if no') : ''}`,
                })),
                { place: { ...own, index: own.index + 1 }, label: `After step ${number}` },
              ]),
            ]}
            onPlace={setMarked}
            onAdd={add}
          />
          <section
            ref={panel}
            className={styles.panel}
            aria-label={
              chosen
                ? `Step ${chosen.number}, ${STEP_KINDS[chosen.step.kind].label}`
                : selected === 'end'
                  ? 'End'
                  : 'Start'
            }
            onKeyDown={(event) => {
              if (event.key === 'Escape') focusNode(selected);
            }}
          >
            {chosen ? (
              <>
                <h2>
                  <Icon name={STEP_KINDS[chosen.step.kind].icon} /> {chosen.number}{' '}
                  {STEP_KINDS[chosen.step.kind].label}
                </h2>
                <StepPanel
                  key={selected}
                  step={chosen.step}
                  options={options}
                  others={others}
                  names={namesAt(workflow, selected)}
                  problems={problems.filter(({ step }) => step === selected)}
                  onChange={(changes, group) =>
                    change(
                      (now) => ({ ...now, steps: changeStep(now.steps, selected, changes) }),
                      group && `${selected} ${group}`,
                    )
                  }
                />
                <div className={styles.row}>
                  <Button variant="ghost" icon="copy" onClick={() => copy(selected)}>
                    Copy
                  </Button>
                  <Button variant="ghost" icon="trash-2" onClick={() => remove(selected)}>
                    Remove
                  </Button>
                </div>
              </>
            ) : selected === 'end' ? (
              <EndPanel workflow={workflow} onChange={change} />
            ) : (
              <>
                <h2>
                  <Icon name="clock" /> Start
                </h2>
                <StartPanel
                  workflow={workflow}
                  others={others}
                  triggers={check.data?.triggers ?? []}
                  problems={problems}
                  onChange={change}
                />
              </>
            )}
          </section>
        </aside>
      </div>

      <Problems problems={problems} refused={refused} all={all} onShow={show} />

      {open === 'save' && (
        <SaveDialog
          workflow={workflow}
          baseVersion={saved && base.version}
          onSaved={(version) => {
            clearDraft(draftName);
            setBase({ version, content });
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open === 'simulate' && (
        <StartFlow
          workflow={{ ...workflow, version: base.version }}
          isDry
          onStarted={({ id }) => {
            setOpen(null);
            setRunId(id);
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open === 'say' && (
        <SayDialog
          workflow={workflow}
          onChanged={(next) => {
            change((now) => ({ ...now, ...contentOf(next) }));
            select('start');
            setOpen(null);
            toast({
              text: 'Changed. Look at it before you save.',
              action: { label: 'Undo', onClick: () => goBack('undo') },
            });
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {runId && (
        <Dialog title="What it would do" size="side" onClose={() => setRunId(null)}>
          <FlowRunView
            id={runId}
            onStep={(step) => {
              if (!all.some((item) => item.step.id === step)) return; // It is in a sub-workflow.
              setRunId(null);
              select(step);
              focusNode(step);
            }}
          />
        </Dialog>
      )}
    </div>
  );
}

const keyOf = ({ parent, branch, index }: Place) => `${parent ?? ''} ${branch} ${index}`;

interface PaletteProps {
  place: Place;
  places: { place: Place; label: string }[];
  onPlace: (place: Place) => void;
  onAdd: (kind: StepKind) => void;
}

/** The kinds of steps. A click adds one, and it can also be dragged into the drawing. */
function Palette({ place, places, onPlace, onAdd }: PaletteProps) {
  const known = places.some((item) => keyOf(item.place) === keyOf(place));
  return (
    <section className={styles.palette} aria-label="Add a step" data-palette>
      <h2>Add a step</h2>
      <div>
        {KINDS.map((kind) => {
          const { label, icon, about } = STEP_KINDS[kind];
          return (
            <button
              key={kind}
              type="button"
              title={about}
              draggable
              onDragStart={(event) => startDrag(event, { kind })}
              onClick={() => onAdd(kind)}
            >
              <Icon name={icon} size={14} /> {label}
            </button>
          );
        })}
      </div>
      <Select
        aria-label="Where the new step goes"
        value={keyOf(place)}
        options={[
          ...(known ? [] : [{ value: keyOf(place), label: 'At the marked place' }]),
          ...places.map((item) => ({ value: keyOf(item.place), label: item.label })),
        ]}
        onChange={({ target }) => {
          const found = places.find((item) => keyOf(item.place) === target.value);
          if (found) onPlace(found.place);
        }}
      />
    </section>
  );
}

interface EndPanelProps {
  workflow: Workflow;
  onChange: (to: (now: Workflow) => Workflow, group?: string) => void;
}

function EndPanel({ workflow, onChange }: EndPanelProps) {
  return (
    <>
      <h2>
        <Icon name="circle-check" /> End
      </h2>
      <FormField
        label="If a step fails"
        help="Lumi first tries again, if that can help. An email that was sent or a tool that was used cannot be taken back."
      >
        {(control) => (
          <Select
            {...control}
            value={workflow.on_failure}
            options={[
              { value: 'undo', label: 'Take back what the earlier steps did' },
              { value: 'keep', label: 'Keep what the earlier steps did' },
            ]}
            onChange={({ target }) =>
              onChange((now) => ({
                ...now,
                on_failure: target.value as Workflow['on_failure'],
              }))
            }
          />
        )}
      </FormField>
      <FormField label="What is this workflow for?">
        {(control) => (
          <TextArea
            {...control}
            rows={3}
            maxLength={2000}
            value={workflow.description}
            onChange={({ target }) =>
              onChange((now) => ({ ...now, description: target.value }), 'description')
            }
          />
        )}
      </FormField>
    </>
  );
}

interface ProblemsProps {
  problems: FlowProblem[];
  refused: Failure | null;
  all: ReturnType<typeof walk>;
  onShow: (problem: FlowProblem) => void;
}

/** What is wrong, each with a way to the step. */
function Problems({ problems, refused, all, onShow }: ProblemsProps) {
  if (!problems.length) {
    if (!refused) return null;
    return (
      <Notice tone="error" icon="circle-alert" title={refused.title}>
        {refused.message}
      </Notice>
    );
  }
  const count = problems.length;
  return (
    <section className={styles.problems} aria-label="Problems">
      <h2>
        <Icon name="triangle-alert" />{' '}
        <span role="status">
          {count} {count === 1 ? 'problem' : 'problems'}
        </span>
      </h2>
      <ul>
        {problems.map((problem, index) => {
          const number = all.find(({ step }) => step.id === problem.step)?.number;
          return (
            <li key={index}>
              <button type="button" onClick={() => onShow(problem)}>
                {number && <strong>Step {number}: </strong>}
                {problem.text}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

interface SaveDialogProps {
  workflow: Workflow;
  /** Null for the first save. */
  baseVersion: number | null;
  onSaved: (version: number) => void;
  onClose: () => void;
}

/** Each save is a version. A name helps to find it again. */
function SaveDialog({ workflow, baseVersion, onSaved, onClose }: SaveDialogProps) {
  const [createRecord] = useCreateRecordMutation();
  const [updateRecord] = useUpdateRecordMutation();
  const [saveId, setSaveId] = useState(() => crypto.randomUUID());
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const navigate = useNavigate();
  const toast = useToast();
  const theirs = failure?.conflict?.theirs;

  async function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    setIsSaving(true);
    const remark = String(new FormData(event.currentTarget).get('remark') ?? '').trim();
    const changes = contentOf(workflow);
    const result = await saveWithRetry(() =>
      baseVersion
        ? updateRecord({
            id: workflow.id,
            saveId,
            baseVersion: theirs?.version ?? baseVersion,
            changes,
            remark,
          })
        : // The id stays the same, so a simulation from before still belongs to it.
          createRecord({ saveId: workflow.id, record: { kind: 'workflow', ...changes } }),
    );
    setIsSaving(false);
    if ('failure' in result) {
      setFailure(result.failure);
      // After a conflict the next try is another save, on top of the newer version.
      if (result.failure.conflict) setSaveId(crypto.randomUUID());
      return;
    }
    onSaved(result.data.version);
    toast({ text: `Version ${result.data.version} is saved` });
    onClose();
    if (!baseVersion) void navigate(`/workflows/edit?id=${result.data.id}`, { replace: true });
  }

  return (
    <Dialog title="Save version" onClose={onClose}>
      <form className={styles.form} onSubmit={(event) => void save(event)}>
        {baseVersion ? (
          <FormField
            label="Name of this version (optional)"
            name="remark"
            data-autofocus
            maxLength={200}
            autoComplete="off"
            placeholder="Moved to Thursday"
          />
        ) : (
          <p>
            “{workflow.title}” becomes version 1. It can still have problems. It only runs after you
            have simulated it.
          </p>
        )}
        {failure && (
          <Notice tone="error" icon="circle-alert" title={failure.title}>
            {theirs
              ? `Meanwhile version ${theirs.version} was saved in another window. Save again to put yours on top. The other one stays in the history.`
              : `${failure.message} ${failure.fields.map(({ message }) => message).join(' ')}`}
          </Notice>
        )}
        <div className={styles.row}>
          <Button type="submit" loading={isSaving}>
            {theirs ? 'Save mine on top' : 'Save'}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

interface SayDialogProps {
  workflow: Workflow;
  onChanged: (workflow: Workflow) => void;
  onClose: () => void;
}

/** Changes the workflow by a sentence, such as "run it on Thursday". */
function SayDialog({ workflow, onChanged, onClose }: SayDialogProps) {
  const [describe, { isLoading, error }] = useDescribeWorkflowMutation();
  const failure = error && toFailure(error);

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = String(new FormData(event.currentTarget).get('text')).trim();
    if (isLoading || !text) return;
    const { data } = await describe({ text, workflow });
    if (data) onChanged(data.workflow);
  }

  return (
    <Dialog title="Say what should be different" onClose={onClose}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        <FormField label="Change" help="You can undo it, and nothing is saved yet.">
          {(control) => (
            <TextArea
              {...control}
              name="text"
              data-autofocus
              required
              maxLength={4000}
              placeholder="Run it on Thursday instead of Friday"
            />
          )}
        </FormField>
        {failure && (
          <Notice tone="error" icon="circle-alert" title={failure.title}>
            {failure.message}
          </Notice>
        )}
        <div className={styles.row}>
          <Button type="submit" icon="sparkles" loading={isLoading}>
            Change it
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
