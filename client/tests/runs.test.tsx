import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import type {
  Comparison,
  Email,
  Meeting,
  Memory,
  MemoryItem,
  OpenRun,
  Presentation,
  Run,
  Step,
} from '@/types/runs';
import { explainLevel, inLevels, initials } from '@/utils/runs';
import { BACKEND, errorAnswer, linesAnswer, LIVE_URL, server } from './server';
import { renderSignedIn } from './signedIn';

const API = `${BACKEND}/api/v1`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.
const TIME = '2026-01-02T09:00:00Z';

const makeRun = (more: Partial<Run> = {}): Run => ({
  id: 'run-1',
  kind: 'meeting',
  title: 'Alpha steering',
  about: '3 Mar 2026, 15 min, 3 people',
  status: 'done',
  problem: '',
  settings: { checks: 1 },
  root_id: 'run-1',
  parent_id: null,
  from_step: '',
  is_main: true,
  created_at: TIME,
  finished_at: TIME,
  ...more,
});

const makeStep = (key: string, level: number, more: Partial<Step> = {}): Step => ({
  key,
  title: key,
  level,
  status: 'done',
  tries: 1,
  problem: '',
  is_temporary: false,
  is_copied: false,
  ms: 1200,
  model: 'a/smart',
  usd: '0.005',
  made: '{"found": 1}',
  ...more,
});

const makeOpen = (more: Partial<OpenRun> = {}): OpenRun => ({
  run: makeRun(),
  steps: [makeStep('Read', 1)],
  given: 'Rohan: I can own the switch',
  result: null,
  family: [more.run ?? makeRun()],
  usd: '0.005',
  ms: 1200,
  ...more,
});

const quote = { line: 4, who: 'Rohan Mehta', at: '10:07', text: 'I will do that.' };
const meeting: Meeting = {
  day: '2026-03-03',
  minutes: 15,
  people: [{ name: 'Rohan Mehta', times: 2 }],
  summary: 'They cut over on Saturday.',
  decisions: [{ text: 'Cut over on Saturday', quotes: [quote] }],
  actions: [
    { title: 'Send the window', owner: 'Rohan Mehta', due: '2026-03-06', is_sure: true, quotes: [quote], task_id: 'task-1', state: 'added' },
    { title: 'Update the slide', owner: '', due: '', is_sure: false, quotes: [], state: 'known', task_id: 'task-2' },
    { title: 'Book a room', owner: 'Neha', due: '', is_sure: true, quotes: [] },
  ],
  closed: [{ task_id: 'task-9', title: 'Order badges', quotes: [quote] }],
  topics: [],
  projects: [],
  waits: false,
  open_problems: ['The rollback is missing.'],
}; // prettier-ignore

const slides: Presentation = {
  title: 'Alpha',
  subtitle: '',
  slides: [{ title: 'Costs', points: ['40'], notes: 'Speak slowly.' }],
  remarks: ['Slide 2: 90 words, at most 60 fit.'],
  html: '<!doctype html><h1>Alpha</h1><script>parent.hacked = 1</script>',
  sources: ['Your text'],
};

const email: Email = {
  from: 'Ahmed Khan',
  about: 'Budget question',
  message: 'What is the budget?',
  warnings: [{ kind: 'secret', quote: 'your password', why: 'Somebody asks for a secret.' }],
  draft: { subject: 'Re: Budget', text: 'Hi Ahmed', open: ['May he see it?'], needs_reply: true },
  remarks: ['“52,000” is not in the message.'],
  sources: [{ from: 'budget.xlsx, row 2', key: 'key 1' }],
  searched: true,
};

const memory = (id: string, text: string, more: Partial<Memory> = {}): Memory => ({
  kind: 'memory',
  id,
  version: 1,
  created_at: TIME,
  updated_at: TIME,
  text,
  state: 'active',
  reason: '',
  origin: 'chat',
  proof: 'Not before 11, please.',
  said_at: TIME,
  until: null,
  related: [],
  ...more,
});
const remembered = (item: Memory, more: Partial<MemoryItem> = {}): MemoryItem => ({
  memory: item,
  strength: 80,
  uses: 0,
  merged: 0,
  against: [],
  ...more,
});

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const findButton = (name: string | RegExp) => screen.findByRole('button', { name });

/** Remembers what was sent with each change. */
function listen(method: 'post' | 'put' | 'patch' | 'delete', path: string, answer?: object) {
  const sent: unknown[] = [];
  server.use(
    http[method](`${API}${path}`, async ({ request }) => {
      const text = await request.text();
      sent.push(text ? JSON.parse(text) : null);
      return answer ? HttpResponse.json(answer) : new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function showRuns(...opens: OpenRun[]) {
  server.use(
    http.get(`${API}/runs`, ({ request }) => {
      const query = new URL(request.url).searchParams;
      const runs = opens
        .map(({ run }) => run)
        .filter((run) => !query.get('kind') || run.kind === query.get('kind'))
        .filter((run) => !query.get('only_main') || run.is_main);
      return HttpResponse.json({ runs, total: runs.length });
    }),
    http.get(`${API}/runs/:id`, ({ params }) => {
      const open = opens.find(({ run }) => run.id === params.id);
      return open ? HttpResponse.json(open) : errorAnswer(404, 'not_found', 'No such run.');
    }),
  );
}

async function expectAccessible() {
  const { violations } = await axe.run(document.body, { rules: RULES, iframes: false });
  expect(violations).toEqual([]);
}

beforeEach(() => {
  showRuns();
  server.use(
    http.get(`${API}/meetings`, () =>
      HttpResponse.json({ trends: [], projects: [], promises: [] }),
    ),
    http.get(`${API}/models`, () => HttpResponse.json({ providers: [], models: [] })),
  );
});

test('helpers', () => {
  expect(initials('Rohan Kumar Mehta')).toBe('RM');
  expect(initials('Omar')).toBe('O');
  expect(initials('')).toBe('');
  const failed = makeStep('b', 2, { status: 'failed' });
  const levels = inLevels([makeStep('c', 2), makeStep('a', 1), failed]);
  expect(levels.map((group) => group.length)).toEqual([1, 2]);
  expect(explainLevel(levels[1] ?? [])).toContain('One failed; the others kept going.');
  expect(explainLevel([makeStep('a', 1), makeStep('b', 1, { status: 'paused' })])).toBe('');
});

describe('meeting notes', () => {
  test('a transcript becomes a run', async () => {
    const sent = listen('post', '/meetings', { run: makeRun(), is_known: true });
    renderSignedIn('/meetings');
    expect(await screen.findByText('No meetings yet')).toBeVisible();
    fireEvent.click(button('Choose transcript'));
    fireEvent.click(button('Find decisions and tasks'));
    expect(await screen.findByText('Choose a file or paste the text.')).toBeVisible();

    const file = new File(['Rohan: I do it'], 'alpha_steering.vtt');
    fireEvent.change(screen.getByLabelText('File'), { target: { files: [file] } });
    expect(await screen.findByDisplayValue('alpha steering')).toBeVisible();
    showRuns(makeOpen({ result: meeting }));
    fireEvent.click(button('Find decisions and tasks'));
    expect(await screen.findByText(/You had this transcript before/)).toBeVisible();
    expect(sent[0]).toMatchObject({ title: 'alpha steering', text: 'Rohan: I do it' });
  });

  test('shows tasks, quotes and trends', async () => {
    showRuns(makeOpen({ result: meeting }));
    const promise = {
      title: 'Send the window',
      owner: 'Rohan',
      since: '2026-03-03',
      due: '',
      task_id: 'task-1',
      meetings: ['One', 'Two'],
    };
    const trend = { topic: 'Rollback', meetings: 2, of: 3, is_open: true, text: 'came up twice.' };
    server.use(
      http.get(`${API}/meetings`, () =>
        HttpResponse.json({ trends: [trend], projects: [], promises: [promise] }),
      ),
    );
    renderSignedIn('/meetings');
    const found = within(await screen.findByRole('region', { name: 'Decisions and actions' }));
    expect(found.getByRole('link', { name: 'Send the window' })).toHaveAttribute(
      'href',
      '/tasks?task=task-1',
    );
    expect(found.getAllByText('Added to Tasks')).toHaveLength(2);
    expect(found.getByText('Not in Tasks')).toBeVisible();
    expect(found.getByText(/not said clearly/)).toBeVisible();
    const said = within(screen.getByRole('region', { name: 'Who said what' }));
    expect(said.getAllByText('I will do that.')).toHaveLength(1); // One line, three proofs.
    expect(await screen.findByText('Trend over 3 meetings')).toBeVisible();
    expect(screen.getByText(/The rollback is missing/)).toBeVisible();
    await expectAccessible();
  });

  test('news from the feed is shown at once', async () => {
    const running = makeRun({ status: 'running' });
    showRuns(
      makeOpen({ run: running, steps: [makeStep('Find actions', 3, { status: 'running' })] }),
    );
    let isOver = false;
    server.use(
      http.get(LIVE_URL, async () => {
        await waitFor(() => expect(isOver).toBe(true));
        return linesAnswer([{ about: 'run', item: { id: 'run-1', kind: 'meeting' } }]);
      }),
    );
    renderSignedIn('/meetings?id=run-1');
    expect(await screen.findByText('Find actions…')).toBeVisible();
    showRuns(makeOpen({ result: meeting }));
    isOver = true;
    expect(await screen.findByText('They cut over on Saturday.')).toBeVisible();
  });
});

describe('runs', () => {
  const failed = makeOpen({
    run: makeRun({ status: 'partly', problem: 'Find actions: no answer.' }),
    steps: [
      makeStep('Read', 1),
      makeStep('Find actions', 2, { status: 'failed', problem: 'No answer in 30 s.', made: '' }),
      makeStep('Find topics', 2),
      makeStep('Summary', 3, { status: 'paused', problem: 'It waits.' }),
    ],
  });

  test('a failed step is open, and the run can go on or branch off', async () => {
    showRuns(failed);
    const resumed = listen('post', '/runs/run-1/resume', makeRun());
    const again = listen('post', '/runs/run-1/again', makeRun({ id: 'run-2' }));
    renderSignedIn('/runs?id=run-1');
    const details = within(await screen.findByRole('region', { name: 'Step: Find actions' }));
    expect(details.getByText('No answer in 30 s.')).toBeVisible();
    expect(details.getByText('Rohan: I can own the switch')).toBeVisible();
    expect(screen.getByText(/Two steps ran side by side. One failed/)).toBeVisible();
    await expectAccessible();
    fireEvent.click(details.getByRole('button', { name: 'Resume from here' }));
    await waitFor(() => expect(resumed).toHaveLength(1));

    fireEvent.click(button(/^Find topics/));
    fireEvent.click(await findButton('Branch with changes'));
    fireEvent.change(await screen.findByLabelText('What should be different?'), {
      target: { value: 'Shorter' },
    });
    fireEvent.click(button('Start'));
    await waitFor(() =>
      expect(again[0]).toMatchObject({
        from_step: 'Find topics',
        changes: { wish: 'Shorter', model: '', checks: 1 },
      }),
    );
  });

  test('a list to look at and to tidy up', async () => {
    showRuns(failed);
    const removed = listen('delete', '/runs/run-1');
    renderSignedIn('/runs');
    expect(await screen.findByText('Partly failed')).toBeVisible();
    await expectAccessible();
    fireEvent.click(button(/^Delete “Alpha steering”/));
    expect(screen.getByText(/with all its replays/)).toBeVisible();
    fireEvent.click(button('Delete'));
    await waitFor(() => expect(removed).toHaveLength(1));
  });

  test('two runs side by side', async () => {
    const other = makeRun({ id: 'run-2', is_main: false, parent_id: 'run-1' });
    const comparison: Comparison = {
      one: makeRun(),
      two: other,
      steps: [
        { title: 'Read', one: makeStep('Read', 1), two: makeStep('Read', 1, { is_copied: true }), result: 'same' },
        { title: 'Summary', one: null, two: makeStep('Summary', 2), result: 'new' },
      ],
      first: [{ text: 'Rollback: unknown', is_different: true }],
      second: [{ text: 'Rollback: Rohan', is_different: true }],
      changed: 1,
      new: 0,
      gone: 0,
    }; // prettier-ignore
    server.use(http.get(`${API}/runs/compare`, () => HttpResponse.json(comparison)));
    const kept = listen('post', '/runs/run-2/keep', other);
    renderSignedIn('/runs?one=run-1&two=run-2');
    expect(await screen.findByText('1 changed')).toBeVisible();
    expect(screen.getByText('taken over')).toBeVisible();
    expect(screen.getAllByText('Different:')).toHaveLength(2);
    await expectAccessible();
    fireEvent.click(button('Keep the right one as the main result'));
    await waitFor(() => expect(kept).toHaveLength(1));
  });

  test('says so when a run does not exist', async () => {
    renderSignedIn('/runs?id=nothing');
    expect(await screen.findByText('Could not load this run')).toBeVisible();
  });
});

describe('slides and email', () => {
  const deck = makeOpen({ run: makeRun({ kind: 'slides', about: '2 slides' }), result: slides });
  const letter = makeOpen({
    run: makeRun({ id: 'mail-1', root_id: 'mail-1', kind: 'email', title: 'Budget question' }),
    result: email,
  });

  test('the presentation is locked into its frame', async () => {
    showRuns(deck);
    renderSignedIn('/drafts');
    const frame = await screen.findByTitle<HTMLIFrameElement>('Presentation: Alpha');
    expect(frame).toHaveAttribute('sandbox', '');
    expect(frame.srcdoc).toBe(slides.html);
    expect('hacked' in window).toBe(false);
    expect(screen.getByText(/at most 60 fit/)).toBeVisible();
    await expectAccessible();
  });

  test('both forms start their assistant', async () => {
    const decks = listen('post', '/slides', { run: makeRun({ kind: 'slides' }), is_known: false });
    const letters = listen('post', '/emails', { run: letter.run, is_known: false });
    renderSignedIn('/drafts');
    fireEvent.click(await findButton('Create presentation'));
    expect(await screen.findByText('Enter a topic.')).toBeVisible();
    fireEvent.change(screen.getByLabelText(/^Topic/), { target: { value: 'Alpha' } });
    fireEvent.click(button('Create presentation'));
    await waitFor(() =>
      expect(decks[0]).toMatchObject({ topic: 'Alpha', count: 6, template: 'clean' }),
    );
    fireEvent.click(button('Write a draft'));
    expect(await screen.findByText('Paste the message.')).toBeVisible();
    fireEvent.change(screen.getByLabelText('Message to answer'), { target: { value: 'Hi?' } });
    fireEvent.click(button('Write a draft'));
    await waitFor(() => expect(letters[0]).toMatchObject({ text: 'Hi?', use_documents: true }));
  });

  test('a draft can be copied and edited, and never sent', async () => {
    showRuns(letter);
    const saved = listen('put', '/runs/mail-1/draft');
    renderSignedIn('/drafts');
    expect(await screen.findByText('Draft ready')).toBeVisible();
    expect(screen.getByText('Be careful with this message')).toBeVisible();
    expect(screen.queryByRole('button', { name: /send/i })).toBeNull();
    await expectAccessible();
    const write = vi.spyOn(navigator.clipboard, 'writeText');
    fireEvent.click(button('Copy draft'));
    expect(await screen.findByText(/^Copied/)).toBeVisible();
    expect(write).toHaveBeenCalledWith('Subject: Re: Budget\n\nHi Ahmed');
    fireEvent.click(button('Edit'));
    fireEvent.change(screen.getByLabelText('Text'), { target: { value: 'Hello' } });
    fireEvent.click(button('Save'));
    await waitFor(() => expect(saved[0]).toEqual({ subject: 'Re: Budget', text: 'Hello' }));
  });
});

describe('memory', () => {
  const short = memory('m-1', 'Likes short answers', { state: 'conflict', related: ['m-2'] });
  const long = memory('m-2', 'Likes long answers', { state: 'conflict', related: ['m-1'] });
  const old = memory('m-3', 'Likes tea', { state: 'dropped', reason: 'Too old.' });
  const items = [
    remembered(short, { against: [long.text] }),
    remembered(memory('m-4', 'Works in IST'), { uses: 2, merged: 1 }),
    remembered(old),
  ];

  beforeEach(() => {
    server.use(
      http.get(`${API}/memories`, ({ request }) => {
        const words = new URL(request.url).searchParams.get('q') ?? '';
        const found = items.filter(({ memory: item }) => item.text.includes(words));
        const counts = { active: 1, conflict: 1, merged: 0, dropped: 1 };
        return HttpResponse.json({ items: found, counts, is_learning: true });
      }),
      http.get(`${API}/memories/:id`, ({ params }) => {
        const item = items.find(({ memory: one }) => one.id === params.id) as MemoryItem;
        return HttpResponse.json({
          memory: item.memory,
          strength: 80,
          source: { kind: 'message', chat_id: 'chat-1', title: 'Plan my week', said_at: TIME },
          answer: 'You said it in a chat.',
          uses: [{ assistant: 'calendar', times: 2, last_at: TIME }],
          merged: [],
          against: item.memory.state === 'conflict' ? [long] : [],
          versions: 1,
        });
      }),
    );
  });

  test('says why, and lets the user decide a conflict', async () => {
    const decided = listen('post', '/memories/m-2/decide');
    renderSignedIn('/memory');
    expect(await screen.findByText('Conflicts with: “Likes long answers”')).toBeVisible();
    expect(await screen.findByText('You said it in a chat.')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Open the chat “Plan my week”' })).toHaveAttribute(
      'href',
      '/chat?id=chat-1',
    );
    await expectAccessible();
    fireEvent.click(button('Keep “Likes long answers”'));
    await waitFor(() => expect(decided).toEqual([{ keep: 'this' }]));
  });

  test('search, bring back, correct and forget', async () => {
    const back = listen('post', '/memories/m-3/decide');
    const changed = listen('patch', '/memories/m-3');
    const forgotten = listen('delete', '/memories/m-3');
    renderSignedIn('/memory');
    expect(await screen.findByText('used 2 times')).toBeVisible();
    fireEvent.change(screen.getByLabelText('Search memory'), { target: { value: 'tea' } });
    await waitFor(() => expect(screen.queryByText('used 2 times')).toBeNull());
    fireEvent.click(await findButton('Use it again'));
    await waitFor(() => expect(back).toEqual([{ keep: 'back' }]));

    fireEvent.click(button('Edit “Likes tea”'));
    const box = await screen.findByLabelText('What should Lumi remember?');
    fireEvent.change(box, { target: { value: 'Likes green tea' } });
    fireEvent.click(button('Save'));
    await waitFor(() =>
      expect(changed[0]).toMatchObject({ text: 'Likes green tea', base_version: 1 }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

    fireEvent.click(button('Delete “Likes tea”'));
    expect(screen.getByText(/does not learn it again/)).toBeVisible();
    fireEvent.click(button('Forget it'));
    await waitFor(() => expect(forgotten).toHaveLength(1));
  });

  test('tidying up says what it did', async () => {
    listen('post', '/memories/clean', { merged: 2, dropped: 1, conflicts: 0 });
    renderSignedIn('/memory');
    fireEvent.click(await findButton('Clean up'));
    expect(await screen.findByText('2 merged, 1 dropped, 0 to decide')).toBeVisible();
  });
});
