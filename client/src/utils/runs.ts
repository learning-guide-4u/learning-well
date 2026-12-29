import type { Tone } from '@/components/atoms/Pill/Pill';
import type { Run, RunKind, RunStatus, Step, StepStatus } from '@/types/runs';

export const RUN_KINDS: Record<RunKind, string> = {
  meeting: 'Meeting notes',
  slides: 'Presentation',
  email: 'Email draft',
};

export const RUN_STATUS: Record<RunStatus, [Tone, string]> = {
  waiting: ['neutral', 'Waiting'],
  running: ['neutral', 'Working'],
  done: ['success', 'Finished'],
  partly: ['warning', 'Partly failed'],
  failed: ['error', 'Failed'],
  stopped: ['neutral', 'Stopped'],
};

export const STEP_STATUS: Record<StepStatus, [Tone, string]> = {
  waiting: ['neutral', 'Waiting'],
  running: ['neutral', 'Working'],
  done: ['success', 'Done'],
  failed: ['error', 'Failed'],
  paused: ['warning', 'Paused'],
};

export const TEMPLATES = [
  { value: 'clean', label: 'Clean' },
  { value: 'bold', label: 'Bold' },
  { value: 'dark', label: 'Dark' },
];

export const isActive = ({ status }: Run): boolean => status === 'waiting' || status === 'running';

/** The screen that shows what came out. */
export const linkToResult = ({ kind, id }: Run): string =>
  kind === 'meeting' ? `/meetings?id=${id}` : `/drafts?${kind}=${id}`;

/** Steps side by side belong together, in the order in which they ran. */
export function inLevels(steps: Step[]): Step[][] {
  const levels = new Map<number, Step[]>();
  for (const step of steps) levels.set(step.level, [...(levels.get(step.level) ?? []), step]);
  return [...levels].sort(([one], [two]) => one - two).map(([, group]) => group);
}

const NUMBERS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'];
const inWords = (number: number) => NUMBERS[number] ?? String(number);

/** Says in a sentence how steps side by side went. Empty for a single one, or if they still wait. */
export function explainLevel(steps: Step[]): string {
  if (steps.length < 2 || steps.some(({ status }) => status === 'paused')) return '';
  const failed = steps.filter(({ status }) => status === 'failed').length;
  const ran = `${inWords(steps.length)} steps ran side by side.`;
  if (!failed) return ran;
  return `${ran} ${inWords(failed)} failed${failed < steps.length ? '; the others kept going' : ''}.`;
}

/** The first letters of a name, such as "RM". */
export const initials = (name: string): string =>
  name
    .split(/\s+/)
    .map((part) => [...part][0] ?? '')
    .filter((_, index, all) => index === 0 || index === all.length - 1)
    .join('')
    .toUpperCase();
