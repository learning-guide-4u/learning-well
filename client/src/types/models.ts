import type { Assistant } from './work';

/**
 * The shapes for language models and costs, written by hand from the backend's API. Amounts of money
 * are exact texts, such as "0.004215". The backend adds them up, never the app.
 */

export interface OfferedModel {
  id: string;
  input_usd: string | null;
  output_usd: string | null;
  context: number | null;
}

export interface ModelProvider {
  id: string;
  name: string;
  has_key: boolean;
  /** The name of the line in the .env file. The key itself never leaves the backend. */
  key_name: string;
  /** What the provider says it has, or null if it was not asked yet. */
  offers: OfferedModel[] | null;
  problem: string;
}

export interface Model {
  /** Such as anthropic/claude-opus-5-6. */
  id: string;
  name: string;
  provider: string;
  /** For a million tokens, like the other prices. */
  input_usd: string;
  output_usd: string;
  cached_usd: string | null;
  /** From this many tokens on, the two long prices count. */
  long_from: number | null;
  long_input_usd: string | null;
  long_output_usd: string | null;
  context: number;
  is_on: boolean;
  /** Added by the user. */
  is_own: boolean;
  /** Why it cannot be used now, or empty. */
  problem: string;
  /** 0 is the default, 1 the first fallback and so on. Null: it is not asked by itself. */
  place: number | null;
}

export interface ModelList {
  providers: ModelProvider[];
  models: Model[];
  default_is_automatic: boolean;
  fallbacks_are_automatic: boolean;
  prices_checked: string;
}

export interface ModelValues {
  id: string;
  input_usd: string;
  output_usd: string;
  cached_usd: string | null;
  context: number;
  is_on: boolean;
}

export interface Choice {
  default?: string;
  fallbacks?: string[];
  /** The user has seen the warnings and wants it anyway. */
  confirmed?: boolean;
}

export interface ChoiceOutcome {
  changed: boolean;
  /** The model that the checks and warnings are about. */
  model: string;
  checks: { name: string; is_ok: boolean; detail: string }[];
  warnings: string[];
}

/** One try with one model. */
export interface ModelCall {
  id: string;
  model: string;
  purpose:
    | 'reply'
    | 'shorten'
    | 'check'
    | 'compare'
    | 'documents'
    | 'meeting'
    | 'slides'
    | 'email'
    | 'learn'
    | 'route'
    | 'workflow'
    | 'test'
    | 'judge';
  /** "ok", "stopped", or a kind of failure. */
  result: string;
  detail: string;
  started_at: string;
  ms: number;
  messages: number;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  is_estimate: boolean;
  usd: string;
}

export interface Spent {
  chat_id: string | null;
  title: string;
  assistant: Assistant | '';
  started_at: string;
  model: string;
  is_fallback: boolean;
  usd: string;
  calls: ModelCall[];
}

interface Total {
  usd: string;
  replies: number;
  calls: number;
  failed_calls: number;
  failed_usd: string;
}

export interface UsageGroup {
  name: string;
  /** A code for the wording of the instructions, so that two versions can be compared. */
  instructions: string;
  usd: string;
  calls: number;
  failed_calls: number;
  input_tokens: number;
  output_tokens: number;
}

export interface Usage {
  today: Total;
  week: Total;
  month: Total;
  all: Total;
  monthly_budget_usd: number;
  /** The last 7 days, the oldest first. */
  days: { day: string; usd: string; replies: number }[];
  by_model: UsageGroup[];
  by_assistant: UsageGroup[];
}

export interface SentMessage {
  from: 'system' | 'human' | 'ai' | 'tool';
  text: string;
  /** The tools that a model wanted to use. */
  actions?: { name: string; values: unknown }[];
}

export interface CallText {
  sent: SentMessage[];
  tools: string[];
  received: SentMessage | null;
}

export interface ComparedAnswer {
  model: string;
  text: string;
  problem: string;
  ms: number;
  tokens: number;
  usd: string;
}
