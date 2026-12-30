import { fireEvent, screen, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type {
  CategoryScore,
  CostReport,
  HealthReport,
  OwnCase,
  QualityTest,
  Range,
  TestList,
} from '@/types/monitoring';
import { inTen, overspend, sliderTop, usd } from '@/utils/monitoring';
import {
  BACKEND,
  builtIn,
  errorAnswer,
  EXTENSIONS_URL,
  server,
  SETTINGS_URL,
  settings,
} from './server';
import { renderSignedIn } from './signedIn';

const V1 = `${BACKEND}/api/v1`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.
const RUN = '0190f5a2-7c3e-7000-8000-000000000812';
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const range = (middle: number, low: number, high: number): Range => ({ middle, low, high });

const costs: CostReport = {
  days: [
    { day: '2026-01-01', usd: 5 },
    { day: '2026-01-02', usd: 10 },
    { day: '2026-01-03', usd: 4.6 },
  ],
  so_far: 19.6,
  based_on: 9,
  end: range(61, 48, 79),
  totals: Array.from({ length: 101 }, (_, index) => 40 + index / 2),
  course: [
    { day: '2026-01-03', sum: range(21, 20, 24) },
    { day: '2026-01-04', sum: range(41, 30, 50) },
    { day: '2026-01-05', sum: range(61, 48, 79) },
  ],
  quarter: range(180, 150, 220),
  budget: 40,
};

const recent = {
  total: 1,
  items: [
    {
      id: RUN,
      what: 'Meeting notes',
      assistant: 'meeting',
      started_at: '2026-01-03T21:14:00Z',
      ms: 11_200,
      usd: '0.011',
      calls: 6,
      is_failed: false,
    },
  ],
};

const found = {
  id: RUN,
  what: 'Meeting notes',
  started_at: '2026-01-03T21:14:00Z',
  status: 'ok',
  ms: 11_200,
  usd: '0.011',
  hidden: 3,
  steps: [
    { name: 'request', details: {}, status: 'ok', ms: 11_200, usd: null, depth: 0 },
    {
      name: 'Ask the model',
      details: { model: 'a/big' },
      status: 'timeout',
      ms: 900,
      usd: '0.011',
      depth: 1,
    },
  ],
};

const part = (category: string, name: string, more: Partial<CategoryScore> = {}) => ({
  category,
  name,
  cases: 6,
  old: null,
  new: range(0.91, 0.82, 0.97),
  verdict: null,
  difference: null,
  broken: [],
  ...more,
});

const makeTest = (more: Partial<QualityTest>): QualityTest => ({
  id: crypto.randomUUID(),
  kind: 'test',
  status: 'done',
  problem: '',
  assistant: '',
  model: 'a/big',
  repeats: 3,
  created_at: '2026-01-03T10:00:00Z',
  finished_at: '2026-01-03T10:05:00Z',
  answered: 90,
  usd: '0.42',
  result: {
    whole: part('all', 'All questions'),
    categories: [part('calendar', 'Calendar'), part('steps', 'Several steps')],
    is_passed: null,
    says: '0.91 of 1 on average.',
  },
  ...more,
});

const compared = makeTest({
  kind: 'compare',
  assistant: 'calendar',
  result: {
    whole: part('all', 'All questions', {
      old: range(0.88, 0.84, 0.92),
      verdict: 'unsure',
      difference: range(0.03, -0.12, 0.18),
    }),
    categories: [],
    is_passed: false,
    says: 'Not a real difference yet. It is inside the noise.',
  },
});

const list: TestList = {
  items: [makeTest({}), compared],
  total: 2,
  judge: {
    tested_at: '2026-01-02T10:00:00Z',
    model: 'a/big',
    answers: 36,
    close: 0.97,
    swapped: 0,
    spread: 0.2,
    is_trusted: true,
  },
  drift: null,
};

const health: HealthReport = {
  version: '1.0.0',
  is_shared: false,
  has_address: false,
  items: [
    { key: 'export', name: 'Copy on another disk', state: 'note', says: 'Take an export.' },
    { key: 'backup', name: 'Daily copy', state: 'good', says: 'The last copy was made today.' },
  ],
  reports: [
    {
      id: 'abc',
      error: 'KeyError',
      steps: ['app/services/chat.py:12 in send'],
      lumi: '1.0.0',
      python: '3.15',
      system: 'Windows',
      first_at: '2026-01-01T10:00:00Z',
      last_at: '2026-01-02T10:00:00Z',
      count: 2,
    },
  ],
};

beforeEach(() =>
  server.use(
    http.get(`${V1}/costs`, () => HttpResponse.json(costs)),
    http.get(`${V1}/activity`, () => HttpResponse.json(recent)),
    http.get(`${V1}/activity/:id`, ({ params }) =>
      params.id === RUN
        ? HttpResponse.json(found)
        : errorAnswer(404, 'not_found', 'Lumi knows no run with this id.'),
    ),
    http.get(`${V1}/quality-tests`, () => HttpResponse.json(list)),
    http.get(`${V1}/quality-tests/expected`, () =>
      HttpResponse.json({ usd: '0.35', questions: 6, instructions: 'Help with the calendar.' }),
    ),
    http.get(`${V1}/health-report`, () => HttpResponse.json(health)),
  ),
);

test('says how likely a budget is enough, and never calls a guess certain', () => {
  const totals = Array.from({ length: 101 }, (_, index) => index);
  expect([200, 80, 98, 2, -1].map((budget) => inTen(totals, budget))).toEqual([
    'all',
    '8 of 10',
    'more than 9 of 10',
    'fewer than 1 of 10',
    'none of the',
  ]);
  expect(overspend(costs)).toEqual({ usd: 21, early: 1 });
  expect(overspend({ ...costs, budget: 70 })).toBeNull();
  expect(overspend({ ...costs, budget: 0 })).toBeNull();
  expect(sliderTop({ ...costs, budget: 0, end: null, so_far: 0.2 })).toBe(10);
  expect([61, 19.6, 0.0042, 0, 1234.5].map(usd)).toEqual([
    '$61',
    '$19.60',
    '$0.004',
    '$0',
    '$1,235',
  ]);
});

describe('cost and runs', () => {
  const open = async (path = '/monitoring') => {
    const view = renderSignedIn(path);
    await screen.findByRole('heading', { name: 'Cost of this month (USD)' });
    return view;
  };

  test('shows the forecast as a range, and what it does not know', async () => {
    const { container } = await open();
    expect(screen.getByText('about $61')).toBeInTheDocument();
    expect(screen.getByText('probably $48 to $79')).toBeInTheDocument();
    expect(screen.getByText('reached about 1 day early')).toBeInTheDocument();
    expect(screen.getByText(/a range, not a promise/)).toBeInTheDocument();
    await screen.findByRole('region', { name: 'The last runs' });
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
  });

  test('shows no forecast with too little data', async () => {
    server.use(
      http.get(`${V1}/costs`, () =>
        HttpResponse.json({
          ...costs,
          based_on: 2,
          end: null,
          totals: [],
          course: [],
          quarter: null,
        }),
      ),
    );
    await open();
    expect(screen.getByText('Not yet')).toBeInTheDocument();
    expect(screen.getByText(/any number would be a guess/)).toBeInTheDocument();
    expect(screen.queryByText(/8 of 10 results/)).not.toBeInTheDocument();
  });

  test('another budget is tried with the slider, and then saved', async () => {
    let saved: unknown;
    server.use(
      http.patch(SETTINGS_URL, async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json({ settings });
      }),
    );
    const { user } = await open();
    expect(button('This is your budget')).toBeDisabled();
    fireEvent.change(screen.getByRole('slider'), { target: { value: '80' } });
    expect(screen.getByText(/At \$80, you would stay .* in 8 of 10/)).toBeInTheDocument();
    await user.click(button('Make $80 my budget'));
    expect(await screen.findByText('Your budget is now $80 a month')).toBeInTheDocument();
    expect(saved).toEqual({ changes: { monthly_budget_usd: 80 } });
  });

  test('finds a run by its id, without private text', async () => {
    const { user } = await open();
    await user.type(screen.getByRole('textbox', { name: 'Id of the run' }), ` ${RUN} {Enter}`);
    const card = await screen.findByRole('region', { name: 'The run you looked for' });
    expect(card).toHaveTextContent(/2 steps · 11\.2 s · \$0\.011 · 3 private texts hidden/);
    expect(card).toHaveTextContent('model: a/big');
    await user.click(button('Close this run'));
    expect(card).not.toBeInTheDocument();
  });

  test('says so if no run has this id', async () => {
    await open('/monitoring?run=other');
    expect(await screen.findByText(/knows no run with this id/)).toBeInTheDocument();
  });
});

describe('quality and health', () => {
  const open = async () => {
    const view = renderSignedIn('/monitoring/quality');
    await screen.findByRole('heading', { name: 'How good the answers are' });
    return view;
  };

  test('shows scores with ranges, and says when a difference is only noise', async () => {
    const { container } = await open();
    const scores = screen.getByRole('region', { name: 'How good the answers are' });
    expect(scores).toHaveTextContent(/Calendar6 questions0\.910\.82 to 0\.97/);
    const comparison = screen.getByRole('region', { name: 'Is a new wording better?' });
    expect(comparison).toHaveTextContent('Not proven');
    expect(comparison).toHaveTextContent('Not a real difference yet.');
    expect(comparison).toHaveTextContent('from -0.12 to +0.18');
    expect(screen.getByText('It agrees with the fixed grades')).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
  });

  test('a comparison starts with the instructions of now, and tells its price first', async () => {
    let order: Record<string, unknown> = {};
    server.use(
      http.post(`${V1}/quality-tests`, async ({ request }) => {
        order = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...compared, old: '', new: '', answers: [] });
      }),
    );
    const { user } = await open();
    await user.click(button('Compare'));
    const dialog = within(await screen.findByRole('dialog', { name: 'Compare two wordings' }));
    expect(await dialog.findByText(/6 questions\. This will cost about \$0\.35/)).toBeVisible();
    expect(dialog.queryByRole('option', { name: 'Email assistant' })).not.toBeInTheDocument();
    const wording = dialog.getByRole('textbox', { name: 'Proposed instructions' });
    expect(wording).toHaveValue('Help with the calendar.');
    await user.type(wording, ' Be short.');
    await user.click(dialog.getByRole('button', { name: 'Start' }));
    await screen.findByRole('heading', { name: 'How good the answers are' });
    expect(order).toMatchObject({
      kind: 'compare',
      assistant: 'calendar',
      proposed: 'Help with the calendar. Be short.',
      repeats: 3,
      most_usd: '1',
    });
  });

  test('while a test runs, it can be stopped, and no other can start', async () => {
    const running = makeTest({ status: 'running', answered: 12 });
    let stopped = false;
    server.use(
      http.get(`${V1}/quality-tests`, () =>
        HttpResponse.json({
          ...list,
          items: [stopped ? { ...running, status: 'stopped' } : running],
        }),
      ),
      http.post(`${V1}/quality-tests/${running.id}/stop`, () => {
        stopped = true;
        return HttpResponse.json({ ...running, old: '', new: '', answers: [] });
      }),
    );
    const { user } = await open();
    expect(screen.getByText(/12 answers so far/)).toBeInTheDocument();
    expect(button('Test')).toBeDisabled();
    await user.click(button('Stop'));
    expect(await screen.findByText('stopped')).toBeInTheDocument();
    expect(button('Test')).toBeEnabled();
  });

  test('crash reports are off, and show word for word what would be sent', async () => {
    let saved: unknown;
    server.use(
      http.get(SETTINGS_URL, () =>
        HttpResponse.json({
          settings: [...settings, { ...settings[0], name: 'share_crash_reports', value: false }],
        }),
      ),
      http.patch(SETTINGS_URL, async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json({ settings });
      }),
    );
    const { user } = await open();
    const card = screen.getByRole('region', { name: 'Crash reports' });
    expect(card).toHaveTextContent('Nothing is sent');
    expect(within(card).getByLabelText('Crash reports, word for word')).toHaveTextContent(
      'KeyError',
    );
    const toggle = within(card).getByRole('switch');
    expect(toggle).not.toBeChecked();
    await user.click(toggle);
    expect(saved).toEqual({ changes: { share_crash_reports: true } });
  });

  test('a question for an own assistant counts only after a yes', async () => {
    const item: OwnCase = {
      id: crypto.randomUUID(),
      question: 'Which wine fits?',
      good: 'It names one.',
      changes: false,
      is_on: false,
    };
    let saved: unknown;
    server.use(
      http.get(EXTENSIONS_URL, () =>
        HttpResponse.json({ ...builtIn, names: { ...builtIn.names, 'own:1': 'Wine helper' } }),
      ),
      http.get(`${V1}/quality-tests/cases`, () => HttpResponse.json({ cases: [item] })),
      http.put(`${V1}/quality-tests/cases/${item.id}`, async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json({ ...item, is_on: true });
      }),
    );
    const { user } = await open();
    await user.click(await screen.findByRole('checkbox', { name: /Which wine fits/ }));
    expect(saved).toEqual({
      question: 'Which wine fits?',
      good: 'It names one.',
      changes: false,
      is_on: true,
    });
  });
});
