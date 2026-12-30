import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import type { Setting, SettingsChanges, Status } from '@/types/api';
import type { Usage } from '@/types/models';
import type { Safety } from '@/types/safety';
import type { JobPage } from '@/types/work';
import type { Extensions } from '@/types/workflows';

export const BACKEND = 'http://127.0.0.1:8000';
/** The API token, used only to sign in. */
export const TOKEN = 'a-token-only-for-tests';
/** The code in a link made by the open command. */
export const LINK_CODE = 'a-code-only-for-tests';
/** The session that the backend gives in return. */
export const SESSION_TOKEN = 'a-session-only-for-tests';
export const HEALTH_URL = `${BACKEND}/health`;
export const SESSION_URL = `${BACKEND}/api/v1/session`;
export const LINK_URL = `${SESSION_URL}/link`;
export const RENEW_URL = `${SESSION_URL}/renew`;
export const STATUS_URL = `${BACKEND}/api/v1/status`;
export const SETTINGS_URL = `${BACKEND}/api/v1/settings`;

export const JOBS_URL = `${BACKEND}/api/v1/jobs`;
export const USAGE_URL = `${BACKEND}/api/v1/usage`;
export const SAFETY_URL = `${BACKEND}/api/v1/safety`;
export const EXTENSIONS_URL = `${BACKEND}/api/v1/extensions`;
export const LIVE_URL = `${BACKEND}/api/v1/live`;

export const status: Status = {
  version: '0.1.0',
  llm_key_present: true,
  llm_key_problem: '',
  settings_problem: null,
  waiting_for_restart: [],
};

const setting = { source: 'default', applies: 'now', locked: false, waiting_for_restart: false };

export const settings = [
  { ...setting, name: 'request_timeout_seconds', value: 30 },
  { ...setting, name: 'log_level', value: 'info', source: 'environment', locked: true },
  { ...setting, name: 'api_port', value: 8000, applies: 'after_restart' },
  { ...setting, name: 'allowed_origins', value: ['http://127.0.0.1:5173'], source: 'file' },
] as Setting[];

export const noJobs: JobPage = {
  jobs: [],
  total: 0,
  counts: {},
  places: 2,
  places_in_use: 0,
  paused: [],
  unseen: [],
};

export const quiet: Safety = {
  waiting: 0,
  alerts: 0,
  dry_run: false,
  names: { tasks: 'Task assistant', email: 'Email assistant', files: 'Files' },
};

export const builtIn: Extensions = {
  names: {
    personal: 'Personal assistant',
    calendar: 'Calendar assistant',
    email: 'Email assistant',
  },
  assistants: [],
  tools: [],
  corrections: [],
};

const nothing = { usd: '0.00', replies: 0, calls: 0, failed_calls: 0, failed_usd: '0.00' };

export const noUsage: Usage = {
  today: nothing,
  week: nothing,
  month: nothing,
  all: nothing,
  monthly_budget_usd: 0,
  days: ['01', '02', '03', '04', '05', '06', '07'].map((day) => ({
    day: `2026-01-${day}`,
    usd: '0.00',
    replies: 0,
  })),
  by_model: [],
  by_assistant: [],
};

/** An answer that comes line by line. It stays open, unless it is told to end. */
export function linesAnswer(lines: object[], mustEnd = false) {
  const text = lines.map((line) => `${JSON.stringify(line)}\n`).join('');
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(text));
      if (mustEnd) controller.close();
    },
  });
  return new HttpResponse(body, { headers: { 'Content-Type': 'application/x-ndjson' } });
}

/** The settings after a change, as the real backend would answer. */
export function changed(changes: SettingsChanges): Setting[] {
  return settings.map((item) => ({
    ...item,
    value: changes[item.name] ?? item.value,
    source: item.name in changes ? 'file' : item.source,
    waiting_for_restart: item.name in changes && item.applies === 'after_restart',
  }));
}

export function errorAnswer(code: number, name: string, message: string) {
  return HttpResponse.json(
    { error: { code: name, message, fields: [], run_id: 'run-1' } },
    { status: code },
  );
}

export function sessionAnswer(token = SESSION_TOKEN) {
  return HttpResponse.json({ access_token: token, token_type: 'bearer', expires_in: 86_400 });
}

/** A stand-in backend that checks the token and the session as the real one does. */
export const server = setupServer(
  http.get(HEALTH_URL, () => HttpResponse.json({ status: 'ok' })),
  http.post(SESSION_URL, async ({ request }) => {
    const { api_token: typed } = (await request.json()) as { api_token: string };
    return typed === TOKEN && !request.headers.has('Authorization')
      ? sessionAnswer()
      : errorAnswer(401, 'token_rejected', 'The access token is wrong.');
  }),
  http.post(LINK_URL, async ({ request }) => {
    const { code } = (await request.json()) as { code: string };
    return code === LINK_CODE
      ? sessionAnswer()
      : errorAnswer(401, 'link_rejected', 'This sign-in link was already used or is too old.');
  }),
  // Every screen shows the cost of today and the number of jobs, and follows the news.
  http.get(USAGE_URL, () => HttpResponse.json(noUsage)),
  http.get(SAFETY_URL, () => HttpResponse.json(quiet)),
  http.get(EXTENSIONS_URL, () => HttpResponse.json(builtIn)),
  http.get(JOBS_URL, () => HttpResponse.json(noJobs)),
  http.get(LIVE_URL, () => linesAnswer([{ about: 'start' }])),
  http.get(SETTINGS_URL, () => HttpResponse.json({ settings })),
  http.get(STATUS_URL, ({ request }) =>
    request.headers.get('Authorization') === `Bearer ${SESSION_TOKEN}`
      ? HttpResponse.json(status)
      : errorAnswer(401, 'token_rejected', 'The session is missing or wrong.'),
  ),
);
