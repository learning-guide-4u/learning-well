export type Decision = 'allow' | 'ask' | 'block';

/** What needs the attention of the user, and whether the dry run is on. */
export interface Safety {
  waiting: number;
  alerts: number;
  dry_run: boolean;
  /** What each assistant is called. */
  names: Record<string, string>;
}

export type OperationStatus =
  'waiting' | 'approved' | 'done' | 'failed' | 'denied' | 'expired' | 'would' | 'undone';

/** One change that an assistant made or wants to make. */
export interface Operation {
  id: string;
  who: string;
  title: string;
  detail: string;
  lines: string[];
  deed: string;
  /** The message of the user that led to it. */
  asked: string;
  chat_id: string | null;
  rule: string;
  why: string;
  risk: 'low' | 'medium' | 'high';
  status: OperationStatus;
  problem: string;
  record_id: string | null;
  can_undo: boolean;
  created_at: string;
  expires_at: string | null;
  decided_at: string | null;
}

export interface Preview {
  changes: { name: string; before: string; after: string }[];
  /** What stands against it now. */
  problem: string;
}

export type RuleAction = 'any' | 'read' | 'read_write' | 'write' | 'delete' | 'send' | 'use' | 'spend' | 'reveal'; // prettier-ignore

export interface Rule {
  number: number;
  who: string;
  action: RuleAction;
  where: string;
  usd: string | null;
  decision: Decision | 'only';
}

export interface Rules {
  rules: (Rule & { name: string })[];
  who: Record<string, string>;
  areas: Record<string, string>;
  folders: string[];
  /** For a new rule. A number is never used twice. */
  next_number: number;
  changed_at: string | null;
  locked: boolean;
}

export interface Sample {
  who: string;
  action: string;
  place: string;
  /** Not saved yet. */
  rules: Rule[];
}

export interface Verdict {
  decision: Decision;
  rule: string;
  why: string;
}

export interface LogLine {
  number: number;
  at: string;
  who: string;
  deed: string;
  decision: string;
  rule: string;
  what: string;
  place: string;
  why: string;
  /** The words are gone, because the thing was removed for good. */
  is_removed: boolean;
}

export interface LogFilter {
  q: string;
  who: string;
  decision: string;
  since: string;
}

export interface LogCheck {
  is_whole: boolean;
  checked: number;
  problem: string;
  number: number | null;
  seal: string;
  removed: number;
}

/** One call to a model, as the model saw it. */
export interface Sent {
  id: string;
  at: string;
  assistant: string;
  model: string;
  chat_id: string | null;
  text: string;
  /** How many details were replaced by labels. */
  hidden: number;
}

export interface SentPage {
  items: Sent[];
  total: number;
  is_on: boolean;
  may_show: Decision;
  why: string;
}

export interface Revealed {
  text: string;
  details: { label: string; kind: string; value: string }[];
}

export interface Alerts {
  items: {
    id: string;
    kind: string;
    title: string;
    detail: string;
    created_at: string;
    seen_at: string | null;
  }[];
  files: { day: string; who: string; files: number; blocked: number }[];
}

export interface Erased {
  files: number;
  samples: number;
  searched: number;
  left: string[];
}
