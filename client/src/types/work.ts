import type { Priority, Repeat, SavedRecord } from './api';
import type { RunKind } from './runs';

/** The shapes for chats, jobs, reminders and uploads, written by hand from the backend's API. */

export type JobStatus =
  'waiting' | 'running' | 'retrying' | 'done' | 'failed' | 'cancelled' | 'dropped';

export interface Job {
  id: string;
  kind: 'reminder' | 'briefing' | 'import' | 'index' | 'run' | 'workflow' | 'test';
  title: string;
  priority: Priority;
  /** Retrying means that it failed and gets another try. Failed means that it gave up. */
  status: JobStatus;
  /** Why it has not started: its kind is paused, or all places are in use. */
  waits_for: '' | 'pause' | 'place';
  due_at: string;
  next_try_at: string;
  tries: number;
  most_tries: number;
  done: number;
  /** How many parts it has, or 0 if nobody knows yet. */
  total: number;
  /** What it is doing, what came out, or why it failed. */
  note: string;
  /** What happened to it because Lumi was off when it was due. */
  missed: '' | 'late' | 'merged' | 'dropped';
  /** How many missed times it stands for. */
  times: number;
  reminder_id: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export type PausableKind = 'import' | 'briefing' | 'index';

export interface JobPage {
  jobs: Job[];
  total: number;
  /** Of the finished jobs, only those of today. */
  counts: Partial<Record<JobStatus, number>>;
  places: number;
  places_in_use: number;
  paused: PausableKind[];
  /** Reminders that rang and that the user has not seen yet. */
  unseen: Job[];
}

export interface JobQuery {
  status?: JobStatus[];
  since?: string;
  offset?: number;
  limit?: number;
}

export interface Reminder extends SavedRecord {
  kind: 'reminder';
  title: string;
  what: 'reminder' | 'briefing';
  start: { at: string; zone: string };
  repeat: Repeat | null;
  missed: 'late' | 'merge' | 'drop';
  is_on: boolean;
}

export type ReminderValues = Pick<Reminder, 'title' | 'what' | 'start' | 'repeat' | 'missed'>;

export interface ReminderItem {
  reminder: Reminder;
  next_at: string | null;
  last: Job | null;
}

export interface Upload {
  id: string;
  name: string;
  size: number;
  /** How many bytes the backend has. The next piece starts here. */
  received: number;
  status: 'uploading' | 'sent' | 'blocked';
  note: string;
  job: Job | null;
  created_at: string;
}

export interface Chat {
  id: string;
  title: string;
  used_at: string;
}

/** One of Lumi's own, such as "calendar", one of the user, such as "own:<id>", or "auto". */
export type Assistant = string;

/** Who took a message, or a part of it, and why. */
export interface Route {
  assistant: Assistant;
  part: string;
  why: string;
  is_done: boolean;
}

/** Something that an assistant did, such as moving an event, or a source that it used. */
export interface Action {
  done: string;
  title: string;
  detail: string;
  record_id: string | null;
  record_kind: string;
  /** The day on which the calendar shows it now. */
  day: string | null;
}

export interface ReplyCost {
  model: string;
  tokens: number;
  /** Exact, such as "0.004215". */
  usd: string;
  tries: number;
  failed_tries: number;
}

export type ReplyEnd = 'complete' | 'stopped' | 'incomplete';

export interface Message extends SavedRecord {
  kind: 'message';
  conversation_id: string;
  role: 'user' | 'assistant';
  text: string;
  state: ReplyEnd;
  /** Who wrote it. Empty for the user's own messages, and for old ones. */
  assistant: Assistant;
  /** If Lumi has chosen: who did what. */
  routes: Route[];
  actions: Action[];
  /** Why the reply could not be written or finished. */
  problem: string;
}

export interface MessagePage {
  title: string;
  /** The oldest first. */
  messages: Message[];
  has_more: boolean;
  /** By the id of the reply. One that no model has written is not in it. */
  costs: Record<string, ReplyCost>;
  /** The reply that is being written now. */
  writing: string | null;
  /** Lumi does not learn facts about the user from this chat. */
  learning_paused: boolean;
}

/** One piece of a reply. */
export interface ReplyLine {
  /** The length of the whole text with this piece. Only the backend counts it. */
  at: number;
  text: string;
  end: ReplyEnd | null;
  /** When it goes up, the reply is written anew, and this piece is its beginning. */
  round: number;
  /** All of them so far, not only new ones. */
  actions: Action[];
  routes: Route[];
  /** What happens behind the scenes, such as that another model is asked. */
  note: string;
  problem: string;
}

/** One line of the live feed. */
export type News =
  | { about: 'start' }
  | { about: 'job'; item: Job }
  /** Null if the upload was removed. */
  | { about: 'upload'; item: Upload | null }
  /** A step of an assistant has begun or ended. */
  | { about: 'run'; item: { id: string; kind: RunKind } }
  /** A step of a workflow has begun or ended. */
  | { about: 'workflow'; item: { id: string; workflow: string } }
  /** A quality test goes on, or has ended. */
  | { about: 'test'; item: { id: string } }
  /** Something waits for the user, or was decided. */
  | { about: 'safety'; item: { waiting: number; alerts: number } };
