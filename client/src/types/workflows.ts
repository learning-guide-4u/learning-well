import type { Repeat, SavedRecord } from './api';
import type { Operation } from './safety';

/** The shapes for workflows, own assistants, plug-ins and tools, written by hand from the API. */

export type Test = 'is' | 'is_not' | 'contains' | 'is_empty' | 'not_empty' | 'more' | 'less';

interface AnyStep {
  /** Never shown. It stays the same when the step moves, so versions can be compared. */
  id: string;
  title: string;
  if_fails: 'stop' | 'go_on';
}

export interface AssistantStep extends AnyStep {
  kind: 'assistant';
  assistant: string;
  ask: string;
  save_as: string;
}
export interface ActionStep extends AnyStep {
  kind: 'action';
  do: string;
  /** Only for the action "use_tool", such as "weather/forecast". */
  tool: string;
  values: Record<string, string>;
  save_as: string;
}
export interface ConditionStep extends AnyStep {
  kind: 'condition';
  left: string;
  test: Test;
  right: string;
  then: Step[];
  otherwise: Step[];
}
export interface LoopStep extends AnyStep {
  kind: 'loop';
  how: 'each' | 'until';
  over: string;
  item: string;
  left: string;
  test: Test;
  right: string;
  most: number;
  steps: Step[];
}
export interface VariableStep extends AnyStep {
  kind: 'variable';
  name: string;
  value: string;
}
export interface CallStep extends AnyStep {
  kind: 'workflow';
  workflow: string | null;
  /** Always this version, or the newest one. */
  version: number | null;
  values: Record<string, string>;
  save_as: string;
}
export interface ApprovalStep extends AnyStep {
  kind: 'approval';
  text: string;
  minutes: number;
  /** Ring after so many minutes without an answer. 0 means never. */
  remind: number;
  then: 'stop' | 'skip' | 'go_on';
}
export interface ParallelStep extends AnyStep {
  kind: 'parallel';
  steps: Step[];
}

export type Step =
  | AssistantStep
  | ActionStep
  | ConditionStep
  | LoopStep
  | VariableStep
  | CallStep
  | ApprovalStep
  | ParallelStep;
export type StepKind = Step['kind'];

export type TriggerKind = 'time' | 'file' | 'inbox' | 'event' | 'workflow';

/** What starts a workflow. Each kind uses some of the fields. */
export interface Trigger {
  id: string;
  kind: TriggerKind;
  is_on: boolean;
  start: { at: string; zone: string } | null;
  repeat: Repeat | null;
  missed: 'late' | 'merge' | 'drop';
  folder: string;
  pattern: string;
  when: 'starts' | 'ends' | 'added';
  words: string;
  before: number;
  workflow: string | null;
  result: 'done' | 'failed' | 'any';
}

export interface Workflow extends SavedRecord {
  kind: 'workflow';
  title: string;
  description: string;
  variables: Record<string, string>;
  steps: Step[];
  triggers: Trigger[];
  zone: string;
  on_failure: 'undo' | 'keep';
}

export interface FlowProblem {
  text: string;
  /** The id of the step or the trigger. Empty if it is about the whole workflow. */
  step: string;
  field: string;
  is_warning: boolean;
}

export interface Sentence {
  step: string;
  number: string;
  text: string;
}

export interface TriggerItem {
  id: string;
  kind: TriggerKind;
  text: string;
  is_on: boolean;
  problem: string;
}

export type FlowRunStatus =
  'waiting' | 'running' | 'asking' | 'done' | 'failed' | 'stopped' | 'undone' | 'partly';

export interface FlowRun {
  id: string;
  workflow_id: string;
  title: string;
  version: number;
  trigger: { kind: TriggerKind | 'hand'; title?: string };
  is_dry: boolean;
  status: FlowRunStatus;
  problem: string;
  value: string;
  undone: string[];
  /** What could not be taken back. */
  left: string[];
  usd: string;
  created_at: string;
  finished_at: string | null;
}

export interface FlowStep {
  key: string;
  step: string;
  depth: number;
  round: number;
  title: string;
  status: 'waiting' | 'running' | 'done' | 'failed' | 'paused' | 'skipped' | 'undone';
  tries: number;
  problem: string;
  value: string;
  cards: { done: string; title: string; detail: string }[];
  ms: number;
  model: string;
  usd: string;
}

export interface OpenFlowRun {
  run: FlowRun;
  steps: FlowStep[];
  asks: Operation[];
  can_undo: boolean;
  can_resume: boolean;
}

export interface FlowItem {
  id: string;
  title: string;
  description: string;
  version: number;
  updated_at: string;
  steps: number;
  is_tested: boolean;
  problem: string;
  triggers: TriggerItem[];
  next_at: string | null;
  last_run: FlowRun | null;
}

export interface FlowOptions {
  assistants: Record<string, string>;
  actions: {
    name: string;
    title: string;
    fields: { name: string; label: string; is_needed: boolean; hint: string }[];
    gives: string;
  }[];
  tools: { name: string; title: string; needed: string[]; fields: string[]; problem: string }[];
  tests: Record<Test, string>;
}

export interface FlowCheck {
  problems: FlowProblem[];
  sentences: Sentence[];
  triggers: TriggerItem[];
  is_tested: boolean;
}

export interface Difference {
  change: 'added' | 'removed' | 'changed' | 'moved';
  what: 'step' | 'trigger' | 'workflow';
  title: string;
  before: string;
  after: string;
  step: string;
}

export interface ArrivedFlow {
  workflow: Workflow;
  others: string[];
  assistants: OwnAssistant[];
  sentences: Sentence[];
  problems: FlowProblem[];
  warnings: string[];
  missing: string[];
}

// What the user adds to Lumi

export type Area = 'calendar' | 'tasks' | 'notes' | 'documents' | 'tables';

export interface OwnAssistant extends SavedRecord {
  kind: 'assistant';
  title: string;
  purpose: string;
  instructions: string;
  areas: Area[];
  can_write: boolean;
  folder: string;
  tools: string[];
  is_on: boolean;
}

export type ToolMode = 'ask' | 'read' | 'free';

export interface ToolSet {
  id: string;
  kind: 'plugin' | 'server';
  title: string;
  about: string;
  where: string;
  mode: ToolMode;
  is_on: boolean;
  /** How it may be used now, together with the rules. */
  standing: ToolMode | 'blocked' | 'off';
  why: string;
  tools: {
    name: string;
    about: string;
    is_reading: boolean;
    fields: Record<string, string>;
    needed: string[];
  }[];
  had_orders: boolean;
  needs_look: boolean;
}

export interface Correction {
  id: string;
  words: string;
  wrong: string;
  assistant: string;
  created_at: string;
}

export interface Extensions {
  names: Record<string, string>;
  assistants: OwnAssistant[];
  tools: ToolSet[];
  corrections: Correction[];
}
