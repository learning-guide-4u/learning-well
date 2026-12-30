import type { Tone } from '@/components/atoms/Pill/Pill';
import type { Operation, OperationStatus, Rule, RuleAction } from '@/types/safety';

export const STATUS: Record<OperationStatus, [Tone, string]> = {
  waiting: ['warning', 'Waits for you'],
  approved: ['neutral', 'Under way'],
  done: ['success', 'Done'],
  failed: ['error', 'Did not work'],
  denied: ['neutral', 'You said no'],
  expired: ['neutral', 'No answer, so no'],
  would: ['dry', 'Would do'],
  undone: ['neutral', 'Taken back'],
};

export const RISKS: Record<Operation['risk'], [Tone, string]> = {
  low: ['neutral', 'Low risk'],
  medium: ['warning', 'Medium risk'],
  high: ['error', 'High risk'],
};

/** What the log says about each line. */
export const DECISIONS: Record<string, [Tone, string]> = {
  allowed: ['success', 'Allowed'],
  approved: ['success', 'Approved by you'],
  blocked: ['error', 'Blocked'],
  waiting: ['warning', 'Asked you'],
  denied: ['neutral', 'Denied by you'],
  expired: ['neutral', 'No answer in time'],
  would: ['dry', 'Dry run'],
  failed: ['error', 'Failed'],
  undone: ['neutral', 'Taken back'],
  noted: ['neutral', 'Noted'],
};

export const ACTIONS: Record<RuleAction, string> = {
  any: 'Do anything',
  read: 'Read',
  read_write: 'Read and write',
  write: 'Write',
  delete: 'Delete',
  send: 'Send to other people',
  use: 'Use plug-ins and tools',
  spend: 'Spend on models in a day',
  reveal: 'Show hidden details',
};

export const CHOICES: Record<Rule['decision'], [Tone, string]> = {
  allow: ['success', 'Allow'],
  ask: ['warning', 'Ask first'],
  block: ['error', 'Block'],
  only: ['neutral', 'Only here'],
};

/** "Delete the task" becomes "Lumi wants to delete the task". */
export const wish = (title: string): string =>
  `Lumi wants to ${title.charAt(0).toLowerCase()}${title.slice(1)}`;

/** The time left, such as "4:32", or "23 h 10 min" while there is a lot of it. */
export function timeUntil(end: string, now: number): string {
  const seconds = Math.max(0, Math.ceil((Date.parse(end) - now) / 1000));
  if (seconds < 3600) {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }
  const minutes = Math.floor(seconds / 60);
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** Removes what this browser tab still holds: unsaved texts and choices. Not the session. */
export function clearBrowser(): void {
  localStorage.clear();
  for (const name of Object.keys(sessionStorage)) {
    if (name !== 'lumi.session') sessionStorage.removeItem(name);
  }
}
