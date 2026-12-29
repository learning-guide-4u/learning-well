import type { Priority, Repeat, SavedRecord } from './api';

/** The shapes for chats, jobs, reminders and uploads, written by hand from the backend's API. */

export type JobStatus =
  'waiting' | 'running' | 'retrying' | 'done' | 'failed' | 'cancelled' | 'dropped';

export interface Job {
  id: string;
  kind: 'reminder' | 'briefing' | 'import';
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

export type PausableKind = 'import' | 'briefing';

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

export type ReplyEnd = 'complete' | 'stopped' | 'incomplete';

export interface Message extends SavedRecord {
  kind: 'message';
  conversation_id: string;
  role: 'user' | 'assistant';
  text: string;
  state: ReplyEnd;
}

export interface MessagePage {
  title: string;
  /** The oldest first. */
  messages: Message[];
  has_more: boolean;
  /** The reply that is being written now. */
  writing: string | null;
}

/** One piece of a reply. */
export interface ReplyLine {
  /** The length of the whole text with this piece. Only the backend counts it. */
  at: number;
  text: string;
  end: ReplyEnd | null;
}

/** One line of the live feed. */
export type News =
  | { about: 'start' }
  | { about: 'job'; item: Job }
  /** Null if the upload was removed. */
  | { about: 'upload'; item: Upload | null };
