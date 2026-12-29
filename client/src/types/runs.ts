import type { SavedRecord } from './api';

/** The shapes for the assistants that work in steps, and for memories, written by hand. */

export type RunKind = 'meeting' | 'slides' | 'email';
export type RunStatus = 'waiting' | 'running' | 'done' | 'partly' | 'failed' | 'stopped';
export type StepStatus = 'waiting' | 'running' | 'done' | 'failed' | 'paused';
export type Template = 'clean' | 'bold' | 'dark';

/** What can be different in a replay. */
export interface RunChanges {
  /** Empty means that Lumi chooses. */
  model?: string;
  wish?: string;
  /** How often the assistant checks and corrects its own work. */
  checks?: number;
  template?: Template;
}

export interface Run {
  id: string;
  kind: RunKind;
  title: string;
  /** What came out in a few words. */
  about: string;
  /** Partly means that some steps failed, and what the others found is there. */
  status: RunStatus;
  problem: string;
  settings: RunChanges;
  root_id: string;
  parent_id: string | null;
  from_step: string;
  is_main: boolean;
  created_at: string;
  finished_at: string | null;
}

export interface Step {
  key: string;
  title: string;
  /** Steps with the same number run side by side. */
  level: number;
  status: StepStatus;
  tries: number;
  problem: string;
  is_temporary: boolean;
  is_copied: boolean;
  ms: number;
  model: string;
  usd: string;
  /** The beginning of what came out. */
  made: string;
}

export interface OpenRun<Result = unknown> {
  run: Run;
  steps: Step[];
  /** The first lines of what the run works on. */
  given: string;
  result: Result | null;
  /** This run and all its replays, the first one first. */
  family: Run[];
  usd: string;
  ms: number;
}

export interface Line {
  text: string;
  is_different: boolean;
}

export interface Comparison {
  one: Run;
  two: Run;
  steps: {
    title: string;
    one: Step | null;
    two: Step | null;
    result: 'same' | 'changed' | 'new' | 'missing';
  }[];
  first: Line[];
  second: Line[];
  changed: number;
  new: number;
  gone: number;
}

/** What somebody said, with the number of the line. */
export interface Quote {
  line: number;
  who: string;
  at: string;
  text: string;
}

export interface MeetingAction {
  title: string;
  owner: string;
  due: string;
  is_sure: boolean;
  quotes: Quote[];
  task_id?: string | null;
  /** What became of its task. Missing while nothing was added. */
  state?: 'added' | 'known' | 'deleted' | 'followed';
}

export interface Meeting {
  day: string;
  minutes: number;
  people: { name: string; times: number }[];
  summary: string;
  decisions: { text: string; quotes: Quote[] }[];
  actions: MeetingAction[];
  /** Promises from earlier meetings that somebody called done. */
  closed: { task_id: string; title: string; quotes: Quote[] }[];
  topics: { topic: string; is_decided: boolean; quotes: Quote[] }[];
  projects: string[];
  /** The tasks of a replay are only added when the user keeps it. */
  waits: boolean;
  open_problems: string[];
}

export interface Meetings {
  trends: { topic: string; meetings: number; of: number; is_open: boolean; text: string }[];
  projects: { name: string; meetings: number; of: number }[];
  promises: PromiseMade[];
}

export interface PromiseMade {
  title: string;
  owner: string;
  since: string;
  due: string;
  task_id: string;
  /** The names of all meetings in which it came up. */
  meetings: string[];
}

export interface Presentation {
  title: string;
  subtitle: string;
  slides: { title: string; points: string[]; notes: string }[];
  /** What the user should look at, such as a slide with too many words. */
  remarks: string[];
  /** A whole page. It is only shown in a closed frame. */
  html: string;
  sources: string[];
}

export interface EmailDraft {
  subject: string;
  text: string;
  /** Questions that only the user can answer. */
  open: string[];
  needs_reply: boolean;
}

export interface Email {
  from: string;
  about: string;
  message: string;
  warnings: { kind: string; quote: string; why: string }[];
  draft: EmailDraft | null;
  remarks: string[];
  sources: { from: string; key: string }[];
  searched: boolean;
}

export type MemoryState = 'active' | 'conflict' | 'merged' | 'dropped';

export interface Memory extends SavedRecord {
  kind: 'memory';
  text: string;
  state: MemoryState;
  /** Why it was merged or dropped. */
  reason: string;
  origin: string;
  proof: string;
  said_at: string | null;
  until: string | null;
  related: string[];
}

export interface MemoryItem {
  memory: Memory;
  /** How sure Lumi is today, from 0 to 100. */
  strength: number;
  uses: number;
  merged: number;
  /** The texts that it is in conflict with. */
  against: string[];
}

export interface MemoryList {
  items: MemoryItem[];
  counts: Record<MemoryState, number>;
  is_learning: boolean;
}

export interface Why {
  memory: Memory;
  strength: number;
  source: { kind: 'message' | 'chat' | 'you' | 'gone'; chat_id: string | null; title: string };
  /** The answer in plain words. */
  answer: string;
  uses: { assistant: string; times: number; last_at: string }[];
  merged: Memory[];
  against: Memory[];
  versions: number;
}
