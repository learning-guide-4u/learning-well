/** The shapes the backend sends, written by hand from its API. */

export interface Status {
  version: string;
  llm_key_present: boolean;
  /** What to do before the key can be used, or nothing. */
  llm_key_problem: string;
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

export type SettingValue = number | string | boolean | string[];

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
export interface SavedRecord {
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

export type Weekday = 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat' | 'sun';

export interface Repeat {
  every: 'day' | 'week' | 'month' | 'year';
  interval: number;
  weekdays: Weekday[];
  /** 2 is the second such weekday of the month, and -1 is the last one. */
  week_of_month: 1 | 2 | 3 | 4 | -1 | null;
  until: string | null;
  count: number | null;
}

/** One time of a repeating event that is skipped or different. What is null is as usual. */
export interface EventException {
  day: string;
  skipped: boolean;
  start: Due | null;
  end: Due | null;
  title: string | null;
  location: string | null;
  notes: string | null;
  reason: string;
}

/** One record holds all times of a repeating event. */
export interface CalendarEvent extends SavedRecord {
  kind: 'event';
  title: string;
  start: Due;
  end: Due;
  location: string;
  attendees: string[];
  project_id: string | null;
  notes: string;
  repeat: Repeat | null;
  exceptions: EventException[];
}

/** One time of an event, as it takes place. */
export interface CalendarItem {
  event_id: string;
  /** Names this time within its event. It is the day on which it would usually start. */
  day: string;
  start: Due;
  end: Due;
  title: string;
  location: string;
  notes: string;
  exception: 'moved' | 'changed' | null;
  /** The positions of the items in the same list that overlap it. */
  clashes: number[];
}

export interface CalendarPage {
  items: CalendarItem[];
  events: CalendarEvent[];
}

export interface CalendarRange {
  first: string;
  last: string;
  zone: string;
}

/** What the user changed. A field that is missing stays as it is. */
export type EventChanges = Partial<
  Pick<
    CalendarEvent,
    'title' | 'start' | 'end' | 'location' | 'attendees' | 'project_id' | 'notes' | 'repeat'
  >
> & {
  /** Why one time is different. Only for the scope "this". */
  reason?: string;
};

export type Scope = 'this' | 'following' | 'all';

/** What a change to an event did, or would do. */
export interface Outcome {
  /** Null if the whole event is in the trash now. */
  event: CalendarEvent | null;
  /** The new series, after a change to this and the following times. */
  new_event: CalendarEvent | null;
  /** Exceptions that are lost, because the series no longer has their day. */
  dropped: EventException[];
  /** The first few, as a hint. The day is the one of the changed event. */
  clashes: { day: string; event_id: string; title: string; start: Due; end: Due }[];
}

/** How the backend understood a time in words. */
export interface Phrase {
  start: Due;
  end: Due;
  repeat: Repeat | null;
  /** What to do, if the words also say that. */
  title: string;
  /** Something that the user should check. */
  note: string;
  /** The other meaning, if the words can mean two things. */
  other: { start: Due; end: Due } | null;
}

/** From this day, a clock change somewhere moves the event for the user. */
export interface Shift {
  day: string;
  start: string;
  zones: string[];
}

/** One entry in the history of an item. */
export interface Version {
  number: number;
  saved_at: string;
  author: 'user' | 'assistant';
  remark: string | null;
}

export type LumiRecord = Task | Project | Note | CalendarEvent;

/** A folder that Lumi may use, with everything in it. */
export interface AllowedFolder {
  id: string;
  path: string;
  can_write: boolean;
  added_at: string;
  /** False if the folder was moved, or its drive is not connected. */
  is_there: boolean;
}

export interface FileEntry {
  name: string;
  path: string;
  /** Blocked is a link that leads out of the allowed folders, or that is broken. */
  kind: 'folder' | 'file' | 'blocked';
  size: number | null;
  changed_at: string | null;
  is_hidden: boolean;
}

export interface Listing {
  path: string;
  /** The allowed folder that this one is in. */
  root: string;
  can_write: boolean;
  entries: FileEntry[];
  /** There are more entries than these. */
  is_cut: boolean;
}

export interface TextFile {
  path: string;
  text: string;
  /** Sent back to save, so that no other change is overwritten. */
  version: string;
  can_write: boolean;
}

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
