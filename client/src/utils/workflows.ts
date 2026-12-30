import type { Tone } from '@/components/atoms/Pill/Pill';
import type { FieldProblem } from '@/types/api';
import type {
  Area,
  FlowProblem,
  FlowRun,
  FlowRunStatus,
  FlowStep,
  Step,
  StepKind,
  Trigger,
  TriggerKind,
  Workflow,
} from '@/types/workflows';
import { addDays, localZone, today, toInstant } from './dates';

/** Everything the builder does to the steps. Nothing here changes a list, each gives a new one. */

/** Where a new workflow that is not saved yet is kept. */
export const NEW_DRAFT = 'workflow.new';

export const STEP_KINDS: Record<StepKind, { label: string; icon: string; about: string }> = {
  assistant: { label: 'Assistant', icon: 'bot', about: 'Let an assistant think or write' },
  action: { label: 'Action', icon: 'wrench', about: 'Add, list or read something, or use a tool' },
  condition: { label: 'Condition', icon: 'git-branch', about: 'Go one way or the other' },
  loop: { label: 'Loop', icon: 'repeat', about: 'Repeat steps for each item, or until it is so' },
  variable: { label: 'Variable', icon: 'tag', about: 'Keep a value under a name' },
  workflow: { label: 'Sub-workflow', icon: 'workflow', about: 'Run another workflow here' },
  approval: { label: 'Approval', icon: 'shield-check', about: 'Ask you before it goes on' },
  parallel: { label: 'Side by side', icon: 'merge', about: 'Do several steps at the same time' },
};

/** What an own assistant can be allowed to see. */
export const AREAS: Record<Area, string> = {
  calendar: 'Calendar',
  tasks: 'Tasks',
  notes: 'Notes',
  documents: 'Documents',
  tables: 'Tables',
};

export const TRIGGER_KINDS: Record<TriggerKind, { label: string; icon: string }> = {
  time: { label: 'At a time', icon: 'clock' },
  file: { label: 'When a file changes', icon: 'file-text' },
  inbox: { label: 'When a new file arrives', icon: 'inbox' },
  event: { label: 'At a calendar event', icon: 'calendar' },
  workflow: { label: 'After another workflow', icon: 'workflow' },
};

export const FLOW_STATUS: Record<FlowRunStatus, [Tone, string]> = {
  waiting: ['neutral', 'Waiting'],
  running: ['neutral', 'Working'],
  asking: ['warning', 'Waits for you'],
  done: ['success', 'Done'],
  partly: ['warning', 'Partly done'],
  failed: ['error', 'Failed'],
  stopped: ['neutral', 'Stopped'],
  undone: ['warning', 'Undone'],
};

export const FLOW_STEP_STATUS: Record<FlowStep['status'], [Tone, string]> = {
  waiting: ['neutral', 'Waiting'],
  running: ['neutral', 'Working'],
  done: ['success', 'Done'],
  failed: ['error', 'Failed'],
  paused: ['warning', 'Waits for you'],
  skipped: ['neutral', 'Left out'],
  undone: ['neutral', 'Taken back'],
};

export const isUnderWay = ({ status }: FlowRun): boolean =>
  status === 'waiting' || status === 'running' || status === 'asking';

const STARTED: Record<FlowRun['trigger']['kind'], string> = {
  hand: 'by hand',
  time: 'schedule',
  file: 'file changed',
  inbox: 'new file',
  event: 'calendar event',
  workflow: 'other workflow',
};
export const startedBy = ({ is_dry: isDry, trigger }: FlowRun): string =>
  isDry ? 'simulation' : STARTED[trigger.kind];

// New parts

let last = 0;
const newId = (letter: string) => `${letter}${Date.now().toString(36)}${(last += 1).toString(36)}`;

export function newStep(kind: StepKind): Step {
  const base = { id: newId('s'), title: '', if_fails: 'stop' as const };
  switch (kind) {
    case 'assistant':
      return { ...base, kind, assistant: 'personal', ask: '', save_as: '' };
    case 'action':
      return { ...base, kind, do: 'add_task', tool: '', values: {}, save_as: '' };
    case 'condition':
      return { ...base, kind, left: '', test: 'not_empty', right: '', then: [], otherwise: [] };
    case 'loop':
      return {
        ...base,
        kind,
        how: 'each',
        over: '',
        item: 'item',
        left: '',
        test: 'is',
        right: '',
        most: 20,
        steps: [],
      };
    case 'variable':
      return { ...base, kind, name: '', value: '' };
    case 'workflow':
      return { ...base, kind, workflow: null, version: null, values: {}, save_as: '' };
    case 'approval':
      return { ...base, kind, text: 'May I go on?', minutes: 60, remind: 0, then: 'stop' };
    case 'parallel':
      return { ...base, kind, steps: [] };
  }
}

export function newTrigger(kind: TriggerKind): Trigger {
  const zone = localZone();
  const at = toInstant(addDays(today(), 1), '09:00', zone) ?? new Date().toISOString();
  return {
    id: newId('t'),
    kind,
    is_on: true,
    start: kind === 'time' ? { at, zone } : null,
    repeat: null,
    missed: 'late',
    folder: '',
    pattern: '*',
    when: 'starts',
    words: '',
    before: 0,
    workflow: null,
    result: 'done',
  };
}

export function newWorkflow(): Workflow {
  const now = new Date().toISOString();
  return {
    kind: 'workflow',
    id: crypto.randomUUID(),
    version: 1,
    created_at: now,
    updated_at: now,
    title: 'New workflow',
    description: '',
    variables: {},
    steps: [],
    triggers: [],
    zone: localZone(),
    on_failure: 'undo',
  };
}

// The tree of steps

export type Branch = 'steps' | 'then' | 'otherwise';

/** The lists of steps that are inside a step. In an approval, `then` is a word and no list. */
export function branchesOf(step: Step): [Branch, Step[]][] {
  if (step.kind === 'condition') {
    return [
      ['then', step.then],
      ['otherwise', step.otherwise],
    ];
  }
  return step.kind === 'loop' || step.kind === 'parallel' ? [['steps', step.steps]] : [];
}

/** A place in the tree: a list, and the position in it. */
export interface Place {
  /** The step that holds the list, or null for the first level. */
  parent: string | null;
  branch: Branch;
  index: number;
}

export interface Walked {
  step: Step;
  /** Such as 2.1 for the first step inside the second one. */
  number: string;
  place: Place;
  /** The steps around it, from the outside. */
  around: Step[];
}

/** All steps in the order in which they are read, with their numbers. */
export function walk(
  steps: Step[],
  parent: Walked | null = null,
  branch: Branch = 'steps',
  first = 1,
): Walked[] {
  return steps.flatMap((step, index) => {
    const own: Walked = {
      step,
      number: `${parent ? `${parent.number}.` : ''}${first + index}`,
      place: { parent: parent?.step.id ?? null, branch, index },
      around: parent ? [...parent.around, parent.step] : [],
    };
    let count = 1;
    const inside = branchesOf(step).flatMap(([name, list]) => {
      const found = walk(list, own, name, count);
      count += list.length;
      return found;
    });
    return [own, ...inside];
  });
}

/** Lets `work` change one list, wherever it is. */
function changeList(
  steps: Step[],
  { parent, branch }: Omit<Place, 'index'>,
  work: (list: Step[]) => Step[],
): Step[] {
  if (parent === null) return work(steps);
  return steps.map((step) => {
    const lists = branchesOf(step);
    if (!lists.length) return step;
    const changed = lists.map(([name, list]) => [
      name,
      step.id === parent && name === branch
        ? work(list)
        : changeList(list, { parent, branch }, work),
    ]);
    return { ...step, ...Object.fromEntries(changed) } as Step;
  });
}

export const insertStep = (steps: Step[], place: Place, step: Step): Step[] =>
  changeList(steps, place, (list) => list.toSpliced(place.index, 0, step));

export function removeStep(steps: Step[], id: string): Step[] {
  const found = walk(steps).find(({ step }) => step.id === id);
  if (!found) return steps;
  return changeList(steps, found.place, (list) => list.filter((step) => step.id !== id));
}

export function changeStep(steps: Step[], id: string, changes: Partial<Step>): Step[] {
  const found = walk(steps).find(({ step }) => step.id === id);
  if (!found) return steps;
  return changeList(steps, found.place, (list) =>
    list.map((step) => (step.id === id ? ({ ...step, ...changes } as Step) : step)),
  );
}

/** Moves a step to another place, but never into itself. */
export function moveStep(steps: Step[], id: string, target: Place): Step[] {
  const all = walk(steps);
  const found = all.find(({ step }) => step.id === id);
  if (!found) return steps;
  const goal = all.find(({ step }) => step.id === target.parent);
  if (goal && [...goal.around, goal.step].some((step) => step.id === id)) return steps;
  const { place, step } = found;
  const isSameList = place.parent === target.parent && place.branch === target.branch;
  const index = target.index - (isSameList && place.index < target.index ? 1 : 0);
  return insertStep(removeStep(steps, id), { ...target, index }, step);
}

export type Direction = 'up' | 'down' | 'in' | 'out';

/** Where a step goes with Alt and an arrow key. Null if it cannot go there. */
export function nextPlace(steps: Step[], id: string, direction: Direction): Place | null {
  const all = walk(steps);
  const found = all.find(({ step }) => step.id === id);
  if (!found) return null;
  const { place, around } = found;
  const parent = around.at(-1);
  const outer = parent && all.find(({ step }) => step.id === parent.id)?.place;
  const list = parent ? (branchesOf(parent).find(([name]) => name === place.branch)?.[1] ?? []) : steps; // prettier-ignore
  if (direction === 'out') return outer ? { ...outer, index: outer.index + 1 } : null;
  if (direction === 'up') {
    if (place.index > 0) return { ...place, index: place.index - 1 };
    if (place.branch !== 'otherwise') return null;
    return {
      ...place,
      branch: 'then',
      index: parent?.kind === 'condition' ? parent.then.length : 0,
    };
  }
  if (direction === 'down') {
    if (place.index < list.length - 1) return { ...place, index: place.index + 2 };
    return place.branch === 'then' ? { ...place, branch: 'otherwise', index: 0 } : null;
  }
  const before = list[place.index - 1];
  const [branch, inside] = (before && branchesOf(before)[0]) ?? [];
  return before && branch && inside ? { parent: before.id, branch, index: inside.length } : null;
}

/** The same step again, with new ids for everything inside. */
export function copyStep(step: Step): Step {
  const lists = branchesOf(step).map(([name, list]) => [name, list.map(copyStep)]);
  return { ...step, ...Object.fromEntries(lists), id: newId('s') } as Step;
}

const GIVEN = ['today', 'tomorrow', 'now'];
const FROM_TRIGGER = ['trigger.name', 'trigger.path', 'trigger.title', 'trigger.text'];

/** The variables that have a value when the step begins. */
export function namesAt(workflow: Workflow, id: string): string[] {
  const names = [...Object.keys(workflow.variables)];
  const all = walk(workflow.steps);
  const at = all.findIndex(({ step }) => step.id === id);
  const own = all[at];
  for (const { step } of all.slice(0, Math.max(0, at))) {
    names.push(step.kind === 'variable' ? step.name : 'save_as' in step ? step.save_as : '');
  }
  for (const step of own?.around ?? []) {
    if (step.kind === 'loop' && step.how === 'each') names.push(step.item);
  }
  if (own?.step.kind === 'loop' && own.step.how === 'until') {
    // The question at the end of each round knows what the round has made.
    for (const { step } of walk(own.step.steps)) {
      names.push(step.kind === 'variable' ? step.name : 'save_as' in step ? step.save_as : '');
    }
  }
  const fromTrigger = workflow.triggers.some(({ kind }) => kind !== 'time') ? FROM_TRIGGER : [];
  return [...new Set([...names.filter(Boolean), ...GIVEN, ...fromTrigger])];
}

/** Writes variables as a reader wants them: Hello ‹name›. */
const show = (text: string) => text.replace(/\{\{\s*([\w.]+)\s*\}\}/g, '‹$1›');
const cut = (text: string, most = 60) =>
  text.length > most ? `${text.slice(0, most - 1)}…` : text;

interface Names {
  assistants: Record<string, string>;
  actions: Record<string, string>;
  tests: Record<string, string>;
  workflows: Record<string, string>;
}

/** What a step does, in a few words. */
export function describeStep(step: Step, names: Names): string {
  if (step.title) return step.title;
  const compare = 'test' in step ? `${show(step.left) || '…'} ${names.tests[step.test] ?? ''} ${show(step.right)}`.trim() : ''; // prettier-ignore
  switch (step.kind) {
    case 'assistant':
      return cut(show(step.ask)) || 'Say what it should do';
    case 'action': {
      // A bare number, such as the days to look at, says nothing here.
      const first = Object.values(step.values).find((text) => text && !/^-?\d+$/.test(text));
      const what = step.do === 'use_tool' ? step.tool || 'Use a tool' : names.actions[step.do];
      return cut(`${what ?? step.do}${first ? `: ${show(first)}` : ''}`);
    }
    case 'condition':
      return cut(`If ${compare}`);
    case 'loop':
      return cut(step.how === 'each' ? `For each ${step.item} in ${show(step.over) || '…'}` : `Repeat until ${compare}`); // prettier-ignore
    case 'variable':
      return cut(`${step.name || '…'} = ${show(step.value)}`);
    case 'workflow':
      return (step.workflow && names.workflows[step.workflow]) || 'Choose a workflow';
    case 'approval':
      return cut(show(step.text));
    case 'parallel':
      return 'All at the same time';
  }
}

/**
 * Says which step a refused field belongs to. The backend names the way to it, such as
 * "workflow.steps.1.loop.steps.0.action.save_as".
 */
export function findRefused(workflow: Workflow, fields: FieldProblem[]): FlowProblem[] {
  return fields.map(({ field, message }) => {
    let steps: Step[] = workflow.steps;
    let step = '';
    let name = '';
    const parts = field.split('.');
    parts.forEach((part, index) => {
      const number = Number(part);
      if (!/^\d+$/.test(part)) {
        name = part;
        return;
      }
      if (parts[index - 1] === 'triggers') {
        step = workflow.triggers[number]?.id ?? '';
        return;
      }
      const found = steps[number];
      if (!found) return;
      step = found.id;
      const next = parts.slice(index + 1).find((one) => ['steps', 'then', 'otherwise'].includes(one)); // prettier-ignore
      steps = branchesOf(found).find(([branch]) => branch === next)?.[1] ?? [];
    });
    return { text: message, step, field: name, is_warning: false };
  });
}

// Undo and redo

export interface History {
  now: Workflow;
  past: Workflow[];
  future: Workflow[];
  /** What was changed last. Typing in one field is one step back, not one for each letter. */
  group: string;
}

export type HistoryAction =
  | { type: 'change'; to: (now: Workflow) => Workflow; group?: string }
  | { type: 'undo' }
  | { type: 'redo' }
  | { type: 'reset'; to: Workflow };

const MOST_BACK = 200;

export function historyReducer(state: History, action: HistoryAction): History {
  const { now, past, future, group } = state;
  switch (action.type) {
    case 'change': {
      const next = action.to(now);
      if (next === now) return state;
      const isSame = Boolean(action.group) && action.group === group;
      return {
        now: next,
        past: isSame ? past : [...past, now].slice(-MOST_BACK),
        future: [],
        group: action.group ?? '',
      };
    }
    case 'undo': {
      const before = past.at(-1);
      if (!before) return state;
      return { now: before, past: past.slice(0, -1), future: [now, ...future], group: '' };
    }
    case 'redo': {
      const [next, ...rest] = future;
      if (!next) return state;
      return { now: next, past: [...past, now], future: rest, group: '' };
    }
    case 'reset':
      return startHistory(action.to);
  }
}

export const startHistory = (now: Workflow): History => ({
  now,
  past: [],
  future: [],
  group: '',
});

const CONTENT = [
  'title', 'description', 'variables', 'steps', 'triggers', 'zone', 'on_failure',
] as const; // prettier-ignore

/** What a save sends. The backend sets the rest itself. */
export const contentOf = (workflow: Workflow): Partial<Workflow> =>
  Object.fromEntries(CONTENT.map((name) => [name, workflow[name]]));

// Drawing

export const NODE = { width: 232, height: 64 };
const GAP = { x: 28, y: 44 };
const FRAME = { side: 16, top: 12, bottom: 20 };
const EMPTY = 56;

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}
export interface Drawing {
  width: number;
  height: number;
  nodes: { id: string; x: number; y: number }[];
  /** Lines between the steps, as SVG paths. */
  links: { path: string; label?: { text: string; x: number; y: number }; hasArrow: boolean }[];
  /** The frames around what is repeated or runs side by side. */
  frames: Box[];
  /** Where a new step can go. */
  gaps: { place: Place; x: number; y: number }[];
}

/** A line that goes down, across and down again, with round corners. */
function line(x1: number, y1: number, x2: number, y2: number, across = y1 + 16): string {
  if (Math.abs(x1 - x2) < 1) return `M${x1} ${y1}V${y2}`;
  const side = x2 > x1 ? 1 : -1;
  const r = Math.min(8, Math.abs(x2 - x1) / 2, Math.max(0, y2 - across), across - y1);
  return (
    `M${x1} ${y1}V${across - r}Q${x1} ${across} ${x1 + side * r} ${across}` +
    `H${x2 - side * r}Q${x2} ${across} ${x2} ${across + r}V${y2}`
  );
}

/**
 * Works out where each step stands. A list of steps goes from the top to the bottom, around one
 * middle line. Its lines come in at the top and leave at the bottom, both in the middle.
 */
export function draw(steps: Step[]): Drawing {
  const drawing: Drawing = { width: 0, height: 0, nodes: [], links: [], frames: [], gaps: [] };
  const { nodes, links, frames, gaps } = drawing;

  const columnsOf = (step: Step): [Branch, Step[]][] =>
    step.kind === 'parallel' ? step.steps.map((one) => ['steps', [one]]) : branchesOf(step);

  function widthOfList(list: Step[]): number {
    return Math.max(NODE.width, ...list.map(widthOf));
  }
  function widthOf(step: Step): number {
    const columns = columnsOf(step);
    if (!columns.length) return NODE.width;
    const inside = columns.reduce((sum, [, list]) => sum + widthOfList(list) + GAP.x, -GAP.x);
    return Math.max(NODE.width, inside) + (step.kind === 'condition' ? 0 : 2 * FRAME.side);
  }

  /** Draws a list below `y` and returns where it ends. */
  function drawList(
    list: Step[],
    parent: string | null,
    branch: Branch,
    middle: number,
    y: number,
    canAdd = true,
    first = 0,
  ): number {
    // prettier-ignore
    let end = y;
    list.forEach((step, index) => {
      const top = end + GAP.y;
      links.push({ path: line(middle, end, middle, top), hasArrow: true });
      if (canAdd) gaps.push({ place: { parent, branch, index: first + index }, x: middle, y: end + GAP.y / 2 - 2 }); // prettier-ignore
      end = drawStep(step, middle, top);
    });
    if (canAdd) {
      const space = list.length ? GAP.y / 2 : EMPTY / 2;
      gaps.push({ place: { parent, branch, index: list.length }, x: middle, y: end + space });
      const after = end + space * 2;
      links.push({ path: line(middle, end, middle, after), hasArrow: false });
      return after;
    }
    return end;
  }

  function drawStep(step: Step, middle: number, y: number): number {
    nodes.push({ id: step.id, x: middle - NODE.width / 2, y });
    const bottom = y + NODE.height;
    const columns = columnsOf(step);
    if (!columns.length && step.kind !== 'parallel') return bottom;
    const width = widthOf(step);
    const isCondition = step.kind === 'condition';
    const top = isCondition ? bottom : bottom + FRAME.top;
    if (!isCondition) links.push({ path: line(middle, bottom, middle, top), hasArrow: false });
    const inside = columns.reduce((sum, [, list]) => sum + widthOfList(list) + GAP.x, -GAP.x);
    let left = middle - inside / 2;
    const ends: [number, number][] = [];
    columns.forEach(([branch, list], index) => {
      const own = widthOfList(list);
      const center = left + own / 2;
      left += own + GAP.x;
      const start = columns.length > 1 ? top + 30 : top;
      if (columns.length > 1) {
        const text = isCondition ? (branch === 'then' ? 'Yes' : 'No') : '';
        links.push({
          path: line(middle, top, center, start),
          hasArrow: false,
          label: text ? { text, x: center, y: top + 18 } : undefined,
        });
      }
      ends.push([center, drawList(list, step.id, branch, center, start, step.kind !== 'parallel', index)]); // prettier-ignore
    });
    let end = Math.max(top + (columns.length ? 0 : 8), ...ends.map(([, one]) => one));
    if (columns.length > 1) {
      const meet = end + 30;
      for (const [center, one] of ends) links.push({ path: line(center, one, middle, meet, end + 12), hasArrow: false }); // prettier-ignore
      end = meet;
    }
    if (step.kind === 'parallel') {
      gaps.push({ place: { parent: step.id, branch: 'steps', index: step.steps.length }, x: middle, y: end + 14 }); // prettier-ignore
      end += 28;
    }
    if (isCondition) return end;
    frames.push({ x: middle - width / 2, y: top - FRAME.top / 2, width, height: end - top + FRAME.bottom / 2 + FRAME.top / 2 }); // prettier-ignore
    links.push({ path: line(middle, end, middle, end + FRAME.bottom / 2), hasArrow: false });
    return end + FRAME.bottom / 2;
  }

  const width = widthOfList(steps) + 2 * GAP.x;
  const middle = width / 2;
  nodes.push({ id: 'start', x: middle - NODE.width / 2, y: 12 });
  const end = drawList(steps, null, 'steps', middle, 12 + NODE.height);
  links.push({ path: line(middle, end, middle, end + 14), hasArrow: true });
  nodes.push({ id: 'end', x: middle - NODE.width / 2, y: end + 14 });
  return { ...drawing, width, height: end + 14 + 36 + 16 };
}
