import type { TextPart } from './api';

/** The shapes for documents, answers and their quality, written by hand from the backend's API. */

/** What came out of going through a folder the last time. */
export interface IndexRun {
  is_repair: boolean;
  started_at: string;
  /** Null while it runs, or if it was interrupted. */
  finished_at: string | null;
  done: number;
  total: number;
  changed: number;
  unchanged: number;
  moved: number;
  removed: number;
  failed: number;
  /** Files of a kind that Lumi does not read, such as pictures. */
  other: number;
  /** How many files were done when it was interrupted, or 0. */
  resumed_from: number;
}

export interface IndexedFolder {
  id: string;
  path: string;
  state: 'ready' | 'indexing' | 'damaged' | 'missing' | 'stopped';
  files: number;
  failed: number;
  passages: number;
  /** Passages that can only be found by their words so far. */
  without_meaning: number;
  job_id: string | null;
  run: IndexRun | null;
}

export interface FileProblem {
  path: string;
  name: string;
  problem: string;
  /** The rest of the file could be read. */
  is_partly: boolean;
}

export interface Documents {
  folders: IndexedFolder[];
  problems: FileProblem[];
  /** Whether the small model for the search by meaning is on this computer. */
  has_meaning: boolean;
}

export type DocumentKind = 'text' | 'table' | 'word' | 'pdf';

export interface Question {
  question: string;
  kinds: DocumentKind[];
  since: string | null;
}

export interface Passage {
  key: string;
  name: string;
  path: string;
  folder: string;
  /** Such as "page 3" or "sheet “Summary”". */
  place: string;
  heading: string;
  kind: string;
  changed_at: string;
}

export interface Source {
  /** Its number in the answer, or 0 if the answer does not use it. */
  number: number;
  passage: Passage;
  quote: TextPart[];
  /** The words to mark when the passage is opened. */
  marked: string;
  why: string;
  score: number;
  parts: Record<string, number>;
  /** Other files with the same text. */
  copies: string[];
}

export interface Side {
  name: string;
  path: string;
  place: string;
  quote: string;
  value: string;
  changed_at: string;
  passage: string;
}

export interface Contradiction {
  id: string;
  topic: string;
  sides: Side[];
  found_by: 'indexing' | 'answering';
  found_at: string;
  status: 'open' | 'settled' | 'ignored';
  /** The side that the user marked as correct, counted from 0. */
  choice: number | null;
}

export interface Answer {
  /** Passages: no language model could write an answer, so only the passages are there. */
  status: 'answered' | 'partly' | 'not_found' | 'passages';
  text: string;
  /** What the documents do not say. */
  missing: string;
  sources: Source[];
  ranking: string;
  contradictions: Contradiction[];
  /** Numbers in the answer that are in none of its sources. */
  unproven: string[];
  problem: string;
  /** What was kept away from the model: a closed file, or orders in a document. */
  guarded: string[];
  files: number;
  unread: number;
}

export interface OpenPassage {
  passage: Passage;
  before: string;
  parts: TextPart[];
  after: string;
}

export interface TestQuestion {
  id: string;
  question: string;
  /** The file with the answer. Empty if finding nothing is right. */
  file: string;
  /** Words that the right passage must contain. */
  text: string;
  /** Where the last run found it. 0: not found. Null: not asked yet. */
  place: number | null;
}

export interface QualityRun {
  id: string;
  made_at: string;
  score: number;
  found: number;
  asked: number;
  method: string;
  is_new_method: boolean;
  /** Compared with the run before, only on the questions that both have. */
  change: number | null;
}

export interface Quality {
  questions: TestQuestion[];
  /** The oldest first. */
  runs: QualityRun[];
  month_change: number | null;
}
