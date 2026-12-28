import type { Conflict, FieldProblem } from './api';

export type FailureKind =
  | 'unreachable'
  | 'timed_out'
  | 'token_rejected'
  | 'session_expired'
  | 'link_rejected'
  | 'not_lumi'
  | 'changed_elsewhere'
  | 'outside'
  | 'refused'
  | 'too_many'
  | 'server'
  | 'cancelled';

/** Why a call failed, in words that can be shown to the user. */
export interface Failure {
  kind: FailureKind;
  title: string;
  message: string;
  fields: FieldProblem[];
  /** Leads to the backend's own record of what happened. */
  runId: string | null;
  /** Both versions, only for a record that changed_elsewhere. */
  conflict?: Conflict;
}
