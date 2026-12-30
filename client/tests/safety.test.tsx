import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import type { LogLine, Operation, Rules, Safety, SentPage } from '@/types/safety';
import { timeUntil, wish } from '@/utils/safety';
import { BACKEND, errorAnswer, LIVE_URL, quiet, SAFETY_URL, server, SETTINGS_URL, settings } from './server'; // prettier-ignore
import { renderSignedIn } from './signedIn';

const API = `${BACKEND}/api/v1`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.
const later = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

const operation = (more: Partial<Operation> = {}): Operation => ({
  id: 'op-1',
  who: 'tasks',
  title: 'Delete the task “Old idea”',
  detail: 'It goes to the trash.',
  lines: [],
  deed: 'delete',
  asked: 'Tidy my tasks',
  chat_id: 'chat-1',
  rule: 'R2',
  why: 'The rule R2 says that Lumi asks first.',
  risk: 'medium',
  status: 'waiting',
  problem: '',
  record_id: null,
  can_undo: false,
  created_at: later(0),
  expires_at: later(5),
  decided_at: null,
  ...more,
});

const line = (number: number, more: Partial<LogLine> = {}): LogLine => ({
  number,
  at: '2026-01-02T09:00:00Z',
  who: 'tasks',
  deed: 'write',
  decision: 'allowed',
  rule: 'R1',
  what: `Add the task ${number}`,
  place: '',
  why: 'The rule R1 allows this.',
  is_removed: false,
  ...more,
});

/** Remembers what was sent with each change. */
function listen(method: 'post' | 'put' | 'patch' | 'delete', path: string, answer?: object) {
  const sent: unknown[] = [];
  server.use(
    http[method](`${API}${path}`, async ({ request }) => {
      const text = await request.text();
      sent.push(text ? JSON.parse(text) : new URL(request.url).search);
      return answer ? HttpResponse.json(answer) : new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

let asked: Record<string, Operation[]>;
let state: Safety;

beforeEach(() => {
  asked = {};
  state = { ...quiet };
  server.use(
    http.get(SAFETY_URL, () => HttpResponse.json(state)),
    http.get(`${API}/approvals`, ({ request }) => {
      const query = new URL(request.url).searchParams;
      const all = Object.values(asked).flat();
      const ids = query.getAll('id');
      const items = ids.length
        ? all.filter(({ id }) => ids.includes(id))
        : query.getAll('status').flatMap((status) => asked[status] ?? []);
      return HttpResponse.json({ items });
    }),
  );
});

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const findButton = (name: string | RegExp) => screen.findByRole('button', { name });

test('times and wishes read like words', () => {
  expect(timeUntil('2026-01-01T00:04:32Z', Date.parse('2026-01-01T00:00:00Z'))).toBe('4:32');
  expect(timeUntil('2026-01-01T23:10:00Z', Date.parse('2026-01-01T00:00:00Z'))).toBe('23 h 10 min');
  expect(timeUntil('2026-01-01T00:00:00Z', Date.parse('2026-01-02T00:00:00Z'))).toBe('0:00');
  expect(wish('Delete it')).toBe('Lumi wants to delete it');
});

describe('Approvals', () => {
  test('a question pops up on any screen, and a yes is sent once', async () => {
    let tell: (() => void) | undefined;
    server.use(
      http.get(LIVE_URL, () => {
        const body = new ReadableStream<Uint8Array>({
          start(controller) {
            const say = (text: object) =>
              controller.enqueue(new TextEncoder().encode(`${JSON.stringify(text)}\n`));
            say({ about: 'start' });
            tell = () => say({ about: 'safety', item: { waiting: 1, alerts: 0 } });
          },
        });
        return new HttpResponse(body);
      }),
      http.get(`${API}/approvals/op-1/preview`, () =>
        HttpResponse.json({
          changes: [{ name: 'Old idea', before: 'It is there', after: 'To the trash.' }],
          problem: '',
        }),
      ),
    );
    const { user } = renderSignedIn('/privacy');
    server.use(
      http.get(`${API}/alerts`, () => HttpResponse.json({ items: [], files: [] })),
      http.get(`${API}/privacy/sent`, () =>
        HttpResponse.json({ items: [], total: 0, is_on: true, may_show: 'allow', why: '' }),
      ),
    );
    await screen.findByText('Nothing has been sent to a model yet.');
    await waitFor(() => expect(tell).toBeDefined());
    asked.waiting = [operation()];
    state.waiting = 1;
    tell?.();

    const popup = await screen.findByRole('dialog', {
      name: 'Lumi wants to delete the task “Old idea”',
    });
    expect(within(popup).getByText(/Task assistant/)).toHaveTextContent(
      'you asked: “Tidy my tasks”',
    );
    expect(within(popup).getByText(/Expires in [45]:\d\d/)).toBeInTheDocument();
    expect(popup.contains(document.activeElement)).toBe(true);
    expect(document.activeElement?.tagName).toBe('P'); // A key that is pressed now decides nothing.
    await user.click(button('Preview as a dry run'));
    expect(await within(popup).findByText('To the trash.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Approvals & dry run/ })).toHaveTextContent('1');

    const sent = listen('post', '/approvals', {
      items: [operation({ status: 'done', can_undo: true })],
    });
    asked.waiting = [];
    state.waiting = 0;
    await user.dblClick(button('Approve this time'));
    expect(await screen.findByText('Done: Delete the task “Old idea”')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(sent).toEqual([{ ids: ['op-1'], decision: 'approve' }]);
    const undone = listen('post', '/approvals/op-1/undo', { items: [] });
    await user.click(button('Undo'));
    await waitFor(() => expect(undone).toHaveLength(1));
  });

  test('closing the pop-up decides nothing, and an old question does not pop up', async () => {
    asked.waiting = [operation(), operation({ id: 'old', chat_id: null, created_at: later(-60) })];
    state.waiting = 2;
    const { user } = renderSignedIn('/');
    const popup = await screen.findByRole('dialog');
    await user.click(within(popup).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).toBeNull(); // A call to the backend would fail the test.
  });

  test('the screen groups questions of one request, and shows what was done', async () => {
    asked.waiting = [
      operation({ title: 'Send an invite to Neha' }),
      operation({ id: 'op-2', title: 'Send an invite to Ahmed' }),
      operation({ id: 'op-3', chat_id: 'chat-2', title: 'Remember a fact' }),
    ];
    asked.done = [
      operation({ id: 'op-4', title: 'Add the task “Buy milk”', status: 'done', can_undo: true }),
      operation({ id: 'op-5', title: 'Move “Sync”', status: 'expired' }),
    ];
    const { user, container } = renderSignedIn('/approvals');
    expect(await screen.findByText('Lumi wants to do 2 things')).toBeInTheDocument();
    expect(screen.getByText('Lumi wants to remember a fact')).toBeInTheDocument();
    expect(await screen.findByText('No answer, so no')).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    const sent = listen('post', '/approvals', { items: [] });
    await user.click(screen.getAllByRole('button', { name: 'Deny' })[0] as HTMLElement);
    await waitFor(() => expect(sent).toEqual([{ ids: ['op-1', 'op-2'], decision: 'deny' }]));
    server.use(
      http.post(`${API}/approvals/op-4/undo`, () =>
        errorAnswer(400, 'refused', 'This was changed again since.'),
      ),
    );
    await user.click(button('Undo: Add the task “Buy milk”'));
    expect(await screen.findByText(/Not taken back. This was changed/)).toBeInTheDocument();
  });

  test('the dry run is announced on every screen, and its list can be run for real', async () => {
    state.dry_run = true;
    asked.would = [operation({ status: 'would', expires_at: null })];
    const { user } = renderSignedIn('/approvals');
    expect(await screen.findByText('The dry run is on.')).toBeInTheDocument();
    expect(await findButton('Run it for real')).toBeDisabled();
    const sent = listen('patch', '/settings', { settings });
    state.dry_run = false;
    await user.click(screen.getByRole('switch', { name: /Dry run/ }));
    await waitFor(() => expect(sent).toEqual([{ changes: { dry_run: false } }]));
    await waitFor(() => expect(button('Run it for real')).toBeEnabled());
    expect(screen.queryByText('The dry run is on.')).toBeNull();
  });
});

const rules: Rules = {
  rules: [
    { number: 2, name: 'R2', who: 'all', action: 'delete', where: '*', usd: null, decision: 'ask' },
    {
      number: 4,
      name: 'R4',
      who: 'all',
      action: 'spend',
      where: '*',
      usd: '2.00',
      decision: 'ask',
    },
  ],
  who: { all: 'All assistants', tasks: 'Task assistant' },
  areas: { tasks: 'tasks', people: 'other people' },
  folders: ['D:\\Work\\*'],
  next_number: 7,
  changed_at: null,
  locked: false,
};

describe('Rules', () => {
  beforeEach(() => {
    server.use(
      http.get(`${API}/rules`, () => HttpResponse.json(rules)),
      http.get(`${API}/folders`, () => HttpResponse.json({ folders: [] })),
      http.post(`${API}/rules/check`, async ({ request }) => {
        const { where } = (await request.json()) as { where: string };
        return HttpResponse.json({
          problem: where.includes('[') ? 'This pattern is not valid' : '',
        });
      }),
    );
  });

  test('a rule is checked and tried before it is saved', async () => {
    const { user, container } = renderSignedIn('/rules');
    expect(await screen.findByText('Spend more than $2.00 in a day')).toBeInTheDocument();
    expect(screen.getByText('$2.00 per assistant')).toBeInTheDocument();
    await user.click(button('Add rule'));
    const where = screen.getByLabelText('Where');
    fireEvent.change(where, { target: { value: 'D:\\Work\\[' } });
    expect(await screen.findByText('This pattern is not valid.')).toBeInTheDocument();
    expect(button('Save rule')).toBeDisabled();
    fireEvent.change(where, { target: { value: 'tasks' } });
    await waitFor(() => expect(button('Save rule')).toBeEnabled());
    await user.selectOptions(screen.getByLabelText('Who'), 'tasks');
    await user.selectOptions(screen.getByLabelText('Decision'), 'block');

    const tried = listen('post', '/rules/test', {
      decision: 'block',
      rule: 'R7',
      why: 'R7 blocks.',
    });
    await user.click(button('Run test'));
    expect(await screen.findByText('Result: Block (R7)')).toBeInTheDocument();
    const rule = { number: 7, who: 'tasks', action: 'read_write', where: 'tasks', usd: null, decision: 'block' }; // prettier-ignore
    const old = rules.rules.map((item) => ({ ...item, name: undefined }));
    expect(tried).toEqual([
      { who: 'tasks', action: 'write', place: 'tasks', rules: [...old, rule] },
    ]);
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    // A result for another question would mislead.
    await user.selectOptions(screen.getByLabelText('Decision'), 'ask');
    expect(screen.queryByText('Result: Block (R7)')).toBeNull();

    const saved = listen('put', '/rules', rules);
    await user.click(button('Save rule'));
    expect(await screen.findByText(/R7 is saved/)).toBeInTheDocument();
    expect(saved).toEqual([{ rules: [...old, { ...rule, decision: 'ask' }] }]);
  });

  test('a removed rule can come back', async () => {
    const { user } = renderSignedIn('/rules');
    const saved = listen('put', '/rules', rules);
    await user.click(await findButton('Remove R2'));
    await user.click(await findButton('Undo'));
    await waitFor(() => expect(saved).toHaveLength(2));
    expect(saved.map((body) => (body as Rules).rules.length)).toEqual([1, 2]);
  });
});

describe('Audit log', () => {
  const total = 10_000;
  const starts: (string | null)[] = [];

  beforeEach(() => {
    starts.length = 0;
    server.use(
      http.get(`${API}/audit`, ({ request }) => {
        const query = new URL(request.url).searchParams;
        if (query.get('q') === 'nothing') return HttpResponse.json({ items: [], total: 0 });
        const before = Number(query.get('before') ?? total + 1);
        starts.push(query.get('before'));
        const size = Math.min(Number(query.get('limit')), before - 1);
        const items = Array.from({ length: size }, (_, index) => line(before - 1 - index));
        return HttpResponse.json({ items, total });
      }),
    );
  });

  test('a very long log draws only what is in view, and loads more while scrolling', async () => {
    renderSignedIn('/audit');
    const list = await screen.findByRole('list', { name: 'Audit log' });
    expect(within(list).getAllByRole('listitem').length).toBeLessThan(40);
    expect(screen.getByText(/Showing 100 of 10,000/)).toBeInTheDocument();
    const box = list.parentElement as HTMLElement;
    for (const pages of [2, 3]) {
      box.scrollTop = 1e6;
      fireEvent.scroll(box, { target: { scrollTop: (pages - 1) * 100 * 78 - 700 } });
      await screen.findByText(new RegExp(`Showing ${pages}00 of`));
    }
    expect(within(list).getAllByRole('listitem').length).toBeLessThan(40);
    expect(starts).toEqual([null, '9901', '9801']);
  });

  test('the check says plainly whether something was changed', async () => {
    const { user, container } = renderSignedIn('/audit');
    const good = { is_whole: true, checked: 1284, problem: '', number: null, seal: 'abc123', removed: 2 }; // prettier-ignore
    listen('post', '/audit/verify', good);
    await user.click(await findButton('Verify log'));
    expect(await screen.findByText(/1,284 entries checked. No change found./)).toBeInTheDocument();
    expect(screen.getByText('abc123')).toBeInTheDocument();
    const problem = 'Entry 902 was changed after it was written.';
    listen('post', '/audit/verify', { ...good, is_whole: false, problem, number: 902 });
    await user.click(button('Verify log'));
    expect(await screen.findByText(new RegExp(problem))).toBeInTheDocument();
    expect(screen.queryByText(/No change found/)).toBeNull();
    await user.click(button('Show entry'));
    expect(await screen.findByRole('dialog', { name: 'Entry 902' })).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
  });

  test('a search without a result says so', async () => {
    const { user } = renderSignedIn('/audit');
    await user.type(await screen.findByRole('searchbox'), 'nothing');
    expect(await screen.findByText('Nothing fits')).toBeInTheDocument();
  });
});

describe('Privacy', () => {
  let page: SentPage;

  beforeEach(() => {
    page = {
      items: [
        { id: 'call-1', at: '2026-01-02T09:00:00Z', assistant: 'tasks', model: 'a/smart', chat_id: null, text: 'Ask [PERSON_1] at [EMAIL_1]', hidden: 2 },
      ],
      total: 1,
      is_on: true,
      may_show: 'allow',
      why: 'The rule R5 asks.',
    }; // prettier-ignore
    server.use(
      http.get(`${API}/privacy/sent`, () => HttpResponse.json(page)),
      http.get(`${API}/alerts`, () =>
        HttpResponse.json({
          items: [
            { id: 'spend 1', kind: 'spend', title: 'Spend is 3× higher than usual', detail: '$1.90', created_at: '2026-01-02T09:00:00Z', seen_at: null },
          ],
          files: [{ day: '2026-01-02', who: 'files', files: 12, blocked: 12 }],
        }),
      ),
      http.get(SETTINGS_URL, () =>
        HttpResponse.json({ settings: [...settings, { ...settings[0], name: 'hide_personal', value: true }] }),
      ),
      http.get(`${API}/erase`, () => HttpResponse.json({ counts: { tasks: 143, notes: 1 }, word: 'ERASE' })),
    ); // prettier-ignore
  });

  test('labels are shown, and the details only after asking', async () => {
    page.may_show = 'ask';
    const { user, container } = renderSignedIn('/privacy');
    expect((await screen.findByText('[PERSON_1]')).tagName).toBe('MARK');
    const revealed = {
      text: 'Ask Ahmed Khan at ahmed@helio.example',
      details: [{ label: '[PERSON_1]', kind: 'person', value: 'Ahmed Khan' }],
    };
    const sent = listen('post', '/privacy/sent/call-1/reveal', revealed);
    await user.click(button('Show what was hidden'));
    expect(sent).toEqual([]);
    await user.click(button('Show them'));
    expect(await screen.findByText(revealed.text)).toBeInTheDocument();
    expect(sent).toEqual(['?confirm=true']);
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    await user.click(button('Hide again'));
    expect(screen.queryByText(revealed.text)).toBeNull();
  });

  test('an alert is reviewed and put away', async () => {
    const { user } = renderSignedIn('/privacy');
    const seen = listen('post', '/alerts/spend%201/seen');
    await user.click(await findButton(/Got it: Spend is 3×/));
    await waitFor(() => expect(seen).toHaveLength(1));
  });

  test('erasing needs the exact word, and clears the browser too', async () => {
    const { user } = renderSignedIn('/privacy');
    sessionStorage.setItem('lumi.draft.note', '"secret"');
    await user.click(await findButton('Erase everything…'));
    const dialog = screen.getByRole('dialog');
    expect(await within(dialog).findByText(/143 tasks, 1 note/)).toBeInTheDocument();
    const box = within(dialog).getByLabelText('Type ERASE to confirm');
    const confirm = within(dialog).getByRole('button', { name: 'Erase everything' });
    await user.type(box, 'erase');
    expect(confirm).toBeDisabled();
    await user.clear(box);
    await user.type(box, 'ERAS{Enter}'); // Enter does not go around the button.
    expect(confirm).toBeDisabled();
    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();

    const sent = listen('post', '/erase', { files: 12, samples: 300, searched: 4, left: [] });
    await user.click(button('Erase everything…'));
    await user.type(screen.getByLabelText('Type ERASE to confirm'), 'ERASE');
    await user.click(button('Erase everything'));
    expect(await screen.findByText(/found none/)).toBeInTheDocument();
    expect(sent).toEqual([{ word: 'ERASE' }]);
    expect(sessionStorage.getItem('lumi.draft.note')).toBeNull();
    expect(sessionStorage.getItem('lumi.session')).not.toBeNull();
  });

  test('the export is saved as a file', async () => {
    const link = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    Object.assign(URL, { createObjectURL: () => 'blob:1', revokeObjectURL: () => undefined });
    server.use(http.get(`${API}/export`, () => HttpResponse.text('zip')));
    const { user } = renderSignedIn('/privacy');
    await user.click(await findButton('Export my data'));
    expect(await screen.findByText(/The file is in your downloads/)).toBeInTheDocument();
    expect(link).toHaveBeenCalledOnce();
    server.use(http.get(`${API}/export`, () => errorAnswer(500, 'internal', 'The disk is full.')));
    await user.click(button('Export my data'));
    expect(await screen.findByText(/The disk is full/)).toBeInTheDocument();
    link.mockRestore();
  });
});

test('an item in the trash is removed for good only after a question', async () => {
  const record = { id: 'note-1', kind: 'note', title: 'Secret' };
  const item = { record, since: '2026-01-02T09:00:00Z', until: '2026-02-01T09:00:00Z' };
  server.use(
    http.get(`${API}/trash`, () =>
      HttpResponse.json({ items: [item], expiring: [], trash_days: 30 }),
    ),
  );
  const { user } = renderSignedIn('/trash');
  await user.click(await findButton('Remove Secret for good'));
  expect(button('Cancel')).toHaveFocus();
  const sent = listen('delete', '/trash/note-1');
  await user.click(button('Remove for good'));
  expect(await screen.findByText('Removed for good')).toBeInTheDocument();
  expect(sent).toHaveLength(1);
});
