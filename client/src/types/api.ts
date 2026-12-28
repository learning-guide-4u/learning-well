/** The shapes the backend sends, written by hand from its API. */

export interface Status {
  version: string;
  llm_key_present: boolean;
  settings_problem: string | null;
  waiting_for_restart: string[];
}

/** The answer to signing in or renewing. */
export interface SessionResponse {
  access_token: string;
  token_type: 'bearer';
  /** Seconds until the session ends. */
  expires_in: number;
}

export interface FieldProblem {
  field: string;
  message: string;
}

export interface ErrorResponse {
  error: {
    code: string;
    message: string;
    fields: FieldProblem[];
    run_id: string | null;
    conflict?: Conflict | null;
  };
}

export type SettingValue = number | string | string[];

export interface Setting {
  name: string;
  value: SettingValue;
  source: 'default' | 'file' | 'environment' | 'command line';
  applies: 'now' | 'after_restart';
  /** True if the environment or the command line fixes the value. */
  locked: boolean;
  waiting_for_restart: boolean;
}

export interface SettingsResponse {
  settings: Setting[];
}

export type SettingsChanges = Record<string, SettingValue>;

/** What every saved item has. The version goes up by one with each change. */
interface SavedRecord {
  id: string;
  version: number;
  created_at: string;
  updated_at: string;
}

export type Priority = 'low' | 'medium' | 'high';

/** A whole day, such as "2026-03-07", or an exact time and the zone it belongs to. */
export type Due = string | { at: string; zone: string };

export interface Task extends SavedRecord {
  kind: 'task';
  title: string;
  status: 'open' | 'done';
  priority: Priority;
  due: Due | null;
  project_id: string | null;
  notes: string;
}

export interface Project extends SavedRecord {
  kind: 'project';
  title: string;
}

/** Text to keep. The title may be empty. */
export interface Note extends SavedRecord {
  kind: 'note';
  title: string;
  text: string;
  tags: string[];
  pinned: boolean;
}

export type NoteChanges = Partial<Pick<Note, 'title' | 'text' | 'tags' | 'pinned'>>;

/** One entry in the history of an item. */
export interface Version {
  number: number;
  saved_at: string;
  author: 'user' | 'assistant';
  remark: string | null;
}

export type LumiRecord = Task | Project | Note;

/** An item in the trash. It can be of a kind that has no screen yet. */
export interface DatedItem {
  record: { id: string; kind: string; title?: string; text?: string };
  /** When it was deleted, or last used if it is not in the trash. */
  since: string;
  /** When it is removed for good, or goes to the trash if it is not there yet. */
  until: string;
}

export interface Trash {
  items: DatedItem[];
  expiring: DatedItem[];
  trash_days: number;
}

export type TaskChanges = Partial<
  Pick<Task, 'title' | 'status' | 'priority' | 'due' | 'project_id' | 'notes'>
>;

export interface TextPart {
  text: string;
  is_match: boolean;
}

export interface Found<T> {
  record: T;
  /** The title in pieces, so that the matches of a search can be marked. */
  title: TextPart[];
  extract: TextPart[];
  old_version: number | null;
}

export interface RecordPage<T> {
  items: Found<T>[];
  total: number;
}

export interface ListQuery {
  q?: string;
  status?: Task['status'];
  project_id?: string;
  pinned?: boolean;
  /** Also search text that is only in an earlier version. */
  old_versions?: boolean;
  due?: string;
  zone?: string;
  sort?: 'best' | 'changed' | 'due' | 'priority' | 'title';
  descending?: boolean;
  offset?: number;
  limit?: number;
}

/** Two changes to the same item. Nothing was saved, and the user decides. */
export interface Conflict {
  mine: LumiRecord;
  theirs: LumiRecord;
  fields: string[];
  combined: LumiRecord | null;
  lines_to_check: number[];
}
