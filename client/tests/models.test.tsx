import { render, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import { CallList } from '@/components/organisms/CallList/CallList';
import type { ChoiceOutcome, Model, ModelList, Spent } from '@/types/models';
import { exactUsd, showUsd } from '@/utils/money';
import { failedCall, goodCall } from './records';
import { BACKEND, errorAnswer, linesAnswer, noUsage, server, USAGE_URL } from './server';
import { renderSignedIn } from './signedIn';

const MODELS = `${BACKEND}/api/v1/models`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.

const makeModel = (name: string, more: Partial<Model> = {}): Model => ({
  id: `a/${name}`,
  name,
  provider: 'Provider A',
  input_usd: '2.50',
  output_usd: '10.00',
  cached_usd: null,
  long_from: null,
  long_input_usd: null,
  long_output_usd: null,
  context: 128_000,
  is_on: true,
  is_own: false,
  problem: '',
  place: null,
  ...more,
});

const list: ModelList = {
  providers: [
    { id: 'a', name: 'Provider A', has_key: true, key_name: 'A_KEY', offers: null, problem: '' },
    { id: 'b', name: 'Provider B', has_key: false, key_name: 'B_KEY', offers: null, problem: '' },
  ],
  models: [
    makeModel('big', { place: 0 }),
    makeModel('quick', { place: 1 }),
    makeModel('tiny', { place: 2 }),
    makeModel('other', { id: 'b/other', provider: 'Provider B', problem: 'No key' }),
  ],
  default_is_automatic: true,
  fallbacks_are_automatic: true,
  prices_checked: '2026-01-02',
};

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const openModels = async () => {
  const view = renderSignedIn('/models');
  await screen.findByRole('region', { name: 'Models' });
  return view;
};

/** Answers a choice, and remembers what was asked for. */
function answerChoice(...outcomes: Partial<ChoiceOutcome>[]) {
  const asked: unknown[] = [];
  server.use(
    http.post(`${MODELS}/choice`, async ({ request }) => {
      asked.push(await request.json());
      const outcome = outcomes[Math.min(asked.length, outcomes.length) - 1];
      return HttpResponse.json({ changed: false, model: '', checks: [], warnings: [], ...outcome });
    }),
  );
  return asked;
}

beforeEach(() => server.use(http.get(MODELS, () => HttpResponse.json(list))));

test('amounts are short, or exact where they must add up', () => {
  expect(['0.00', '0.42', '0.004215', '0.000000075', '12.5'].map(showUsd)).toEqual([
    '$0.00',
    '$0.42',
    '$0.004',
    '<$0.001',
    '$12.50',
  ]);
  expect(exactUsd('0.000000075')).toBe('$0.000000075');
});

describe('models', () => {
  test('shows prices and roles, and hides what has no key', async () => {
    const { container } = await openModels();
    const table = within(screen.getByRole('region', { name: 'Models' }));
    expect(table.getByRole('row', { name: /^big/ })).toHaveTextContent(
      /\$2\.50.*\$10\.00.*Default/,
    );
    expect(table.getByRole('row', { name: /^quick/ })).toHaveTextContent('Fallback 1');
    expect(table.queryByRole('row', { name: /^other/ })).not.toBeInTheDocument();
    expect(screen.getByText('Models that need another key (1)')).toBeInTheDocument();
    expect(screen.getByText('B_KEY')).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
  });

  test('a model that does not answer cannot become the default, and the reasons are listed', async () => {
    answerChoice({
      model: 'a/quick',
      checks: [
        { name: 'It is in the list', is_ok: true, detail: '' },
        { name: 'It answers a short question', is_ok: false, detail: 'no answer in time' },
      ],
    });
    const { user } = await openModels();
    await user.click(button('Make default: quick'));
    const dialog = await screen.findByRole('dialog', { name: 'Cannot make quick the default' });
    expect(dialog).toHaveTextContent('Nothing was changed. The default stays big.');
    expect(dialog).toHaveTextContent('No: It answers a short questionno answer in time');
    expect(within(dialog).getByRole('button', { name: 'Try again' })).toBeEnabled();
  });

  test('a much dearer model is used only after the user has agreed', async () => {
    const asked = answerChoice(
      { model: 'a/tiny', warnings: ['tiny costs about 9 times as much as big.'] },
      { changed: true, model: 'a/tiny' },
    );
    const { user } = await openModels();
    await user.click(button('Make default: tiny'));
    const dialog = await screen.findByRole('dialog', { name: 'Make tiny the default?' });
    expect(dialog).toHaveTextContent('9 times as much');
    await user.click(within(dialog).getByRole('button', { name: 'Use it anyway' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(asked).toEqual([{ default: 'a/tiny' }, { default: 'a/tiny', confirmed: true }]);
  });

  test('the fallback order can be changed', async () => {
    const asked = answerChoice({ changed: true });
    const { user } = await openModels();
    await user.click(button('Ask tiny earlier'));
    await waitFor(() => expect(asked).toEqual([{ fallbacks: ['a/tiny', 'a/quick'] }]));
    await waitFor(() => expect(button('Do not ask quick')).toBeEnabled());
    await user.click(button('Do not ask quick'));
    await waitFor(() => expect(asked[1]).toEqual({ fallbacks: ['a/tiny'] }));
  });

  test('a new model needs a name and prices, and says why it was refused', async () => {
    const saved: unknown[] = [];
    server.use(
      http.put(MODELS, async ({ request }) => {
        saved.push(await request.json());
        return errorAnswer(422, 'not_possible', 'Provider A did not answer with this model.');
      }),
    );
    const { user } = await openModels();
    await user.click(button('Add model'));
    await user.type(await screen.findByLabelText(/Name of the model/), 'new-one');
    await user.click(button('Try and add'));
    expect(screen.getAllByText('Enter an amount such as 2.50, or 0')).toHaveLength(2);
    await user.type(screen.getByLabelText(/^Input/), '0.15');
    await user.type(screen.getByLabelText(/^Output/), '0.6');
    await user.click(button('Try and add'));
    expect(await screen.findByText(/did not answer with this model/)).toBeInTheDocument();
    expect(saved).toEqual([
      {
        id: 'a/new-one',
        input_usd: '0.15',
        output_usd: '0.6',
        cached_usd: null,
        context: 128_000,
        is_on: true,
      },
    ]);
  });

  test('two models answer the same question side by side', async () => {
    const answer = { problem: '', ms: 1_200, tokens: 50, usd: '0.0125' };
    server.use(
      http.post(`${MODELS}/compare`, () =>
        linesAnswer(
          [
            { ...answer, model: 'a/quick', text: '**Four**' },
            { ...answer, model: 'a/big', text: '', problem: 'The account has no credit left.' },
          ],
          true,
        ),
      ),
    );
    const { user } = await openModels();
    await user.click(button('Compare two'));
    await user.type(await screen.findByLabelText('Question'), 'What is 2 + 2?');
    await user.click(button('Ask both'));
    const quick = await screen.findByRole('region', { name: 'quick' });
    await waitFor(() => expect(quick.querySelector('strong')).toHaveTextContent('Four'));
    expect(quick).toHaveTextContent('1.2 s · 50 tokens · $0.013');
    expect(screen.getByRole('region', { name: 'big' })).toHaveTextContent('no credit left');
  });
});

describe('usage', () => {
  const spent: Spent = {
    chat_id: 'c1',
    title: 'Alpha plan changes',
    assistant: 'calendar',
    started_at: '2026-01-01T09:00:00Z',
    model: 'b/quick',
    is_fallback: true,
    usd: '0.006',
    calls: [failedCall, goodCall],
  };
  const total = { usd: '0.418233', replies: 31, calls: 40, failed_calls: 3, failed_usd: '0.00' };

  beforeEach(() =>
    server.use(
      http.get(USAGE_URL, () =>
        HttpResponse.json({
          ...noUsage,
          today: total,
          month: { ...total, usd: '19.60' },
          monthly_budget_usd: 40,
          days: noUsage.days.map((day, index) => (index === 2 ? { ...day, usd: '2.30' } : day)),
        }),
      ),
      http.get(`${USAGE_URL}/answers`, () => HttpResponse.json({ items: [spent], total: 1 })),
      http.get(`${USAGE_URL}/calls/call-1/text`, () =>
        HttpResponse.json({
          sent: [
            { from: 'system', text: 'You are Lumi' },
            { from: 'human', text: 'Move it' },
          ],
          tools: ['read_calendar'],
          received: null,
        }),
      ),
    ),
  );

  test('shows the sums, the days and every try', async () => {
    const { user, container } = renderSignedIn('/usage');
    expect(await screen.findByText('exactly $0.418233')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: /^\$0\.42 today/ })).toBeInTheDocument();
    expect(screen.getByText('of $40 budget')).toBeInTheDocument();
    expect(screen.getByText(/highest of the last 7 days was Saturday with \$2\.30/)).toBeVisible();
    await user.click(button(/^2 tries for Alpha plan changes/));
    const table = screen.getByRole('region', { name: 'Messages with their costs' });
    expect(table).toHaveTextContent('Another model was asked, because of this: no answer in time.');
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    await user.click(button('What was sent in try 1'));
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(dialog).toHaveTextContent('You are Lumi'));
    expect(dialog).toHaveTextContent('Tools it could use: read_calendar.');
  });
});

test('says which calls only summed up older messages', () => {
  const calls = [{ ...goodCall, purpose: 'shorten' as const }, goodCall];
  render(<CallList calls={calls} onOpen={() => undefined} />);
  const [first, second] = screen.getAllByRole('listitem');
  expect(first).toHaveTextContent('summed up older messages in 3.1 s');
  expect(second).toHaveTextContent('answered in 3.1 s');
});
