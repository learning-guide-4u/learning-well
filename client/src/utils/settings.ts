import type { Setting, SettingValue } from '@/types/api';

interface Field {
  label: string;
  help?: string;
  options?: string[];
  /** The allowed range of a whole number. */
  range?: [number, number];
  isOptional?: boolean;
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
  fallback_on: {
    label: 'Ask another model after',
    help: 'Kinds of failure, separated by commas. Take one out, and Lumi stops there and tells you.',
  },
  model_tries: {
    label: 'Tries with each model',
    range: [1, 5],
    help: 'Only for a failure that can go away by itself, such as a lost connection.',
  },
  model_wait_seconds: {
    label: 'Wait between two tries (seconds)',
    range: [0, 60],
    help: 'It doubles with each further try.',
  },
  model_timeout_seconds: {
    label: 'Longest silence of a model (seconds)',
    range: [5, 600],
    help: 'After this time, it counts as failed.',
  },
  chat_memory_tokens: {
    label: 'Length of a chat that a model reads (tokens)',
    range: [2_000, 200_000],
    help: 'Older messages are summed up. A smaller number makes long chats cheaper.',
  },
  monthly_budget_usd: {
    label: 'Budget for a month (USD)',
    range: [0, 100_000],
    help: 'Shown on the Usage & cost screen. It does not stop anything. 0 means none.',
  },
  learn_from_chats: {
    label: 'Learn about you from chats',
    options: ['true', 'false'],
    help: 'Lumi looks for lasting facts when a chat has been quiet for 5 minutes. See the Memory screen.',
  },
  hide_personal: {
    label: 'Hide personal details from models',
    options: ['true', 'false'],
    help: 'Names, addresses, numbers and secrets are replaced by labels. See the Privacy screen.',
  },
  approval_minutes: {
    label: 'Wait for your approval (minutes)',
    range: [1, 43_200],
    help: 'After this time, no answer counts as no.',
  },
  share_crash_reports: {
    label: 'Send crash reports',
    options: ['false', 'true'],
    help: 'Off unless you want it. See on the Monitoring screen what would be sent.',
  },
  crash_report_address: {
    label: 'Address for crash reports',
    isOptional: true,
    help: 'Begins with https://. Without an address, nothing is ever sent.',
  },
  brand_name: {
    label: 'Slides: name of your brand',
    isOptional: true,
    help: 'Stands at the foot of each slide.',
  },
  brand_color: { label: 'Slides: main colour', help: 'Such as #0b6e69.' },
  brand_accent: { label: 'Slides: second colour', help: 'For marks and highlights.' },
  brand_font: { label: 'Slides: kind of letters', options: ['sans', 'serif', 'mono'] },
  brand_footer: { label: 'Slides: text at the foot', isOptional: true },
  brand_avoid: {
    label: 'Slides: words to avoid',
    isOptional: true,
    help: 'Separated by commas.',
  },
  brand_most_words: { label: 'Slides: most words on one slide', range: [10, 200] },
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
  if (typeof setting.value === 'boolean') return typed === 'true';
  if (Array.isArray(setting.value)) return typed ? typed.split(',').map((part) => part.trim()) : [];
  return typeof setting.value === 'number' ? Number(typed) : typed;
}

/** Returns what is wrong with the text, or undefined. The backend checks everything again. */
export function checkText(text: string, setting: Setting): string | undefined {
  const { range, isOptional } = describeSetting(setting.name);
  if (!text.trim()) return isOptional ? undefined : 'Enter a value';
  if (typeof setting.value !== 'number') return undefined;
  const [min, max] = range ?? [-Infinity, Infinity];
  const isValid = /^\d+$/.test(text.trim()) && Number(text) >= min && Number(text) <= max;
  if (isValid) return undefined;
  return range ? `Enter a whole number between ${min} and ${max}` : 'Enter a whole number';
}
