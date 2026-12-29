import type { Setting, SettingValue } from '@/types/api';

interface Field {
  label: string;
  help?: string;
  options?: string[];
  /** The allowed range of a whole number. */
  range?: [number, number];
  /** Shows a path in letters of equal width. */
  isPath?: boolean;
}

const FIELDS: Record<string, Field> = {
  request_timeout_seconds: { label: 'Request time-out (seconds)', range: [1, 300] },
  log_level: { label: 'Log level', options: ['debug', 'info', 'warning', 'error'] },
  trash_days: {
    label: 'Keep deleted items (days)',
    range: [1, 365],
    help: 'After this time they are removed for good.',
  },
  old_item_days: {
    label: 'Keep forgotten items (days)',
    range: [30, 3650],
    help: 'Finished tasks and chats that nobody touched then go to the trash. Older versions are removed.',
  },
  activity_days: { label: 'Keep activity records (days)', range: [1, 3650] },
  max_parallel_jobs: {
    label: 'Long jobs at the same time',
    range: [1, 16],
    help: 'Such as imports. Reminders never wait for them.',
  },
  api_port: { label: 'API port', range: [1024, 65535] },
  data_folder: {
    label: 'Data folder',
    isPath: true,
    help: 'Must already be a Lumi data folder. To move your data, see the README.',
  },
  allowed_origins: {
    label: 'Allowed page addresses',
    help: 'Pages that may use the backend, separated by commas.',
  },
};

/** How to show a setting. A setting this version does not know is shown by its name. */
export function describeSetting(name: string): Field {
  return FIELDS[name] ?? { label: name };
}

export function toText(value: SettingValue): string {
  return Array.isArray(value) ? value.join(', ') : String(value);
}

/** Turns typed text into the kind of value the setting has. */
export function fromText(text: string, setting: Setting): SettingValue {
  const typed = text.trim();
  if (Array.isArray(setting.value)) return typed.split(',').map((part) => part.trim());
  return typeof setting.value === 'number' ? Number(typed) : typed;
}

/** Returns what is wrong with the text, or undefined. The backend checks everything again. */
export function checkText(text: string, setting: Setting): string | undefined {
  const { range } = describeSetting(setting.name);
  if (!text.trim()) return 'Enter a value';
  if (typeof setting.value !== 'number') return undefined;
  const [min, max] = range ?? [-Infinity, Infinity];
  const isValid = /^\d+$/.test(text.trim()) && Number(text) >= min && Number(text) <= max;
  if (isValid) return undefined;
  return range ? `Enter a whole number between ${min} and ${max}` : 'Enter a whole number';
}
