/** The middle value, and where the true one probably lies. */
export interface Range {
  middle: number;
  low: number;
  high: number;
}

export interface FoundStep {
  name: string;
  details: Record<string, string>;
  status: string;
  ms: number | null;
  usd: string | null;
  /** How deep it lies inside other steps. */
  depth: number;
}

/** A run without anything that the user wrote. */
export interface FoundRun {
  id: string;
  what: string;
  started_at: string;
  status: string;
  ms: number | null;
  usd: string;
  steps: FoundStep[];
  /** How many texts are left out, because they can be private. */
  hidden: number;
}

export interface RecentRun {
  id: string;
  what: string;
  /** The key of a built-in assistant, or "own". */
  assistant: string;
  started_at: string;
  ms: number;
  usd: string;
  calls: number;
  is_failed: boolean;
}

export interface CostReport {
  /** This month until today. */
  days: { day: string; usd: number }[];
  so_far: number;
  /** How many whole days the forecast uses. */
  based_on: number;
  /** Null while there is too little data. */
  end: Range | null;
  /** 101 equally likely results for the whole month, from the cheapest to the dearest. */
  totals: number[];
  /** What the month will have cost at the end of each coming day. */
  course: { day: string; sum: Range }[];
  /** The next 90 days. */
  quarter: Range | null;
  /** In whole dollars. 0 means none. */
  budget: number;
}

export interface HealthItem {
  key: string;
  name: string;
  state: 'good' | 'note' | 'problem';
  says: string;
}

/** All that is in a crash report. Exactly this is sent, if the user allows it. */
export interface CrashReport {
  id: string;
  error: string;
  steps: string[];
  lumi: string;
  python: string;
  system: string;
  first_at: string;
  last_at: string;
  count: number;
}

export interface HealthReport {
  items: HealthItem[];
  version: string;
  reports: CrashReport[];
  is_shared: boolean;
  has_address: boolean;
}

export type TestKind = 'test' | 'compare' | 'judge';
export type Verdict = 'better' | 'worse' | 'same' | 'unsure';

export interface CategoryScore {
  category: string;
  name: string;
  /** How many different questions. Each is asked several times. */
  cases: number;
  /** The current wording. Null in a test without a comparison. */
  old: Range | null;
  new: Range;
  verdict: Verdict | null;
  difference: Range | null;
  /** Questions that were always right before, and are always wrong now. */
  broken: string[];
}

export interface QualityTest {
  id: string;
  kind: TestKind;
  status: 'waiting' | 'running' | 'done' | 'stopped' | 'failed';
  problem: string;
  /** Empty for all assistants that come with Lumi. */
  assistant: string;
  model: string;
  repeats: number;
  created_at: string;
  finished_at: string | null;
  answered: number;
  usd: string;
  result: {
    whole: CategoryScore | null;
    categories: CategoryScore[];
    is_passed: boolean | null;
    says: string;
  };
}

export interface TestAnswer {
  side: 'old' | 'new';
  case_id: string;
  number: number;
  category: string;
  score: number;
  question: string;
  answer: string;
  /** The fixed checks that failed. */
  wrong: string[];
  /** What the judge said. */
  why: string;
}

export interface WholeTest extends QualityTest {
  old: string;
  new: string;
  answers: TestAnswer[];
}

export interface TestList {
  items: QualityTest[];
  total: number;
  /** How the judge did in its last own test. */
  judge: {
    tested_at: string;
    model: string;
    answers: number;
    /** The share of its grades that are at most one step from those of people. */
    close: number;
    swapped: number;
    spread: number;
    is_trusted: boolean;
  } | null;
  /** The last two whole tests side by side. */
  drift: {
    before: string;
    after: string;
    same_model: boolean;
    says: string;
    is_passed: boolean | null;
  } | null;
}

export interface TestOrder {
  save_id: string;
  kind: TestKind;
  assistant?: string;
  proposed?: string;
  repeats?: number;
  most_usd?: string;
}

export interface Expected {
  usd: string;
  questions: number;
  /** The wording of now, as a start for a new one. */
  instructions: string;
}

/** A test question for an own assistant. */
export interface OwnCase {
  id: string;
  question: string;
  /** What a good answer does. */
  good: string;
  /** A good answer changes something in the calendar, tasks or notes. */
  changes: boolean;
  is_on: boolean;
}
