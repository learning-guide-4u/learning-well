import { screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type { Operation } from '@/types/safety';
import type { Message, Route } from '@/types/work';
import type {
  ActionStep,
  ConditionStep,
  Extensions,
  FlowCheck,
  FlowItem,
  FlowOptions,
  FlowRun,
  LoopStep,
  OpenFlowRun,
  Step,
  ToolSet,
  Workflow,
} from '@/types/workflows';
import {
  copyStep,
  draw,
  findRefused,
  historyReducer,
  insertStep,
  moveStep,
  namesAt,
  newStep,
  newWorkflow,
  nextPlace,
  removeStep,
  startHistory,
  walk,
} from '@/utils/workflows';
import { BACKEND, builtIn, errorAnswer, EXTENSIONS_URL, server } from './server';
import { renderSignedIn } from './signedIn';

const API = `${BACKEND}/api/v1`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.
const TIME = '2026-01-01T09:00:00Z';
const saved = { version: 1, created_at: TIME, updated_at: TIME };

const task = (id: string, title = id): ActionStep => ({
  ...(newStep('action') as ActionStep),
  id,
  values: { title },
});
const condition = (id: string, then: Step[], otherwise: Step[] = []): ConditionStep => ({
  ...(newStep('condition') as ConditionStep),
  id,
  then,
  otherwise,
});
const loop = (id: string, steps: Step[]): LoopStep => ({
  ...(newStep('loop') as LoopStep),
  id,
  steps,
});
const flow = (steps: Step[], more: Partial<Workflow> = {}): Workflow => ({
  ...newWorkflow(),
  ...saved,
  id: 'w1',
  title: 'Weekly recap',
  steps,
  ...more,
});

/** The ids of all steps with their numbers. */
const shape = (steps: Step[]) => walk(steps).map(({ step, number }) => `${number} ${step.id}`);

/** Remembers what was sent, and gives an answer. */
function listen<T>(
  method: 'post' | 'patch' | 'delete',
  path: string,
  answer: (body: T) => object | null,
) {
  const sent: T[] = [];
  server.use(
    http[method](`${API}${path}`, async ({ request }) => {
      const text = await request.text();
      const body = (text ? JSON.parse(text) : null) as T;
      sent.push(body);
      const given = answer(body);
      if (given instanceof Response) return given;
      return given ? HttpResponse.json(given) : new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const findButton = (name: string | RegExp) => screen.findByRole('button', { name });
const expectAccessible = async (container: Element) =>
  expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);

describe('the steps', () => {
  const steps = [task('a'), condition('b', [task('c')], [task('d')]), loop('e', [task('f')])];

  test('have numbers, and can be added and removed anywhere', () => {
    expect(shape(steps)).toEqual(['1 a', '2 b', '2.1 c', '2.2 d', '3 e', '3.1 f']);
    const more = insertStep(steps, { parent: 'b', branch: 'otherwise', index: 0 }, task('x'));
    expect(shape(more)).toEqual(['1 a', '2 b', '2.1 c', '2.2 x', '2.3 d', '3 e', '3.1 f']);
    expect(shape(removeStep(more, 'b'))).toEqual(['1 a', '2 e', '2.1 f']);
    expect(steps).toHaveLength(3); // The old list stays as it was, so undo can show it.
  });

  test('move with the keyboard into others and out again', () => {
    const go = (list: Step[], id: string, way: 'up' | 'down' | 'in' | 'out') => {
      const place = nextPlace(list, id, way);
      return place ? moveStep(list, id, place) : null;
    };
    expect(shape(go(steps, 'e', 'up') ?? [])[1]).toBe('2 e');
    expect(shape(go(steps, 'a', 'down') ?? [])[0]).toBe('1 b');
    expect(shape(go(steps, 'e', 'in') ?? [])).toContain('2.2 e');
    expect(shape(go(steps, 'c', 'down') ?? [])).toContain('2.1 c'); // From “yes” to “no”
    expect(shape(go(steps, 'f', 'out') ?? [])).toContain('4 f');
    expect(go(steps, 'a', 'up')).toBeNull();
    expect(moveStep(steps, 'b', { parent: 'b', branch: 'then', index: 0 })).toBe(steps);
  });

  test('a copy has its own ids everywhere', () => {
    const copy = copyStep(steps[1] ?? task('?'));
    const ids = walk([copy]).map(({ step }) => step.id);
    expect(new Set([...ids, 'b', 'c', 'd']).size).toBe(6);
  });

  test('only know what was made before them', () => {
    const early = { ...task('a'), save_as: 'first' };
    const late = { ...task('z'), save_as: 'last' };
    const inside = { ...loop('e', [task('f')]), item: 'one' };
    const names = namesAt(flow([early, inside, late], { variables: { who: 'me' } }), 'f');
    expect(names).toEqual(expect.arrayContaining(['first', 'one', 'who', 'today']));
    expect(names).not.toContain('last');
  });

  test('a refused field leads to its step', () => {
    const field = 'workflow.steps.1.condition.otherwise.0.action.save_as';
    expect(findRefused(flow(steps), [{ field, message: 'Not a name.' }])).toEqual([
      { text: 'Not a name.', step: 'd', field: 'save_as', is_warning: false },
    ]);
  });

  test('stand in the drawing without covering each other', () => {
    const { nodes, width, height } = draw(steps);
    expect(nodes.map(({ id }) => id).sort()).toEqual(['a', 'b', 'c', 'd', 'e', 'end', 'f', 'start']); // prettier-ignore
    for (const one of nodes) {
      expect(one.x).toBeGreaterThanOrEqual(0);
      expect(one.x + 232).toBeLessThanOrEqual(width);
      expect(one.y).toBeLessThan(height);
      for (const two of nodes) {
        const isApart = Math.abs(one.x - two.x) >= 232 || Math.abs(one.y - two.y) >= 64;
        expect(one === two || isApart).toBe(true);
      }
    }
  });
});

test('undo takes back typing as one step, and redo ends with a new change', () => {
  const named = (title: string) => (now: Workflow) => ({ ...now, title });
  let state = startHistory(flow([]));
  for (const title of ['A', 'Ab', 'Abc']) {
    state = historyReducer(state, { type: 'change', to: named(title), group: 'title' });
  }
  state = historyReducer(state, { type: 'undo' });
  expect(state.now.title).toBe('Weekly recap');
  state = historyReducer(state, { type: 'redo' });
  expect(state.now.title).toBe('Abc');
  state = historyReducer(state, { type: 'undo' });
  state = historyReducer(state, { type: 'change', to: named('Other') });
  expect(state.future).toEqual([]);
  for (let count = 0; count < 300; count += 1) {
    state = historyReducer(state, { type: 'change', to: named(`${count}`) });
  }
  expect(state.past).toHaveLength(200);
});

describe('one box for everything', () => {
  const routes: Route[] = [
    { assistant: 'calendar', part: 'Sort out my week', why: 'It is about events.', is_done: true },
    { assistant: 'email', part: 'what Ahmed said', why: 'It is about a message.', is_done: true },
  ];
  const message = (id: string, more: Partial<Message>): Message => ({
    ...saved,
    kind: 'message',
    id,
    conversation_id: 'c1',
    role: 'assistant',
    text: '',
    state: 'complete',
    assistant: 'calendar',
    routes: [],
    actions: [],
    problem: '',
    ...more,
  });
  let messages: Message[];

  beforeEach(() => {
    messages = [];
    server.use(
      http.get(`${API}/chats`, () => HttpResponse.json({ chats: [], total: 0 })),
      http.get(`${API}/chats/c1/messages`, () =>
        HttpResponse.json({ title: 'Week', messages, has_more: false, costs: {}, writing: null }),
      ),
    );
  });

  test('Lumi chooses, says why, and learns when it was wrong', async () => {
    const question = message('m1', { role: 'user', text: 'Sort out my week', assistant: '' });
    const reply = message('r1', { text: 'Done.', routes });
    const sent = listen<object>('post', '/chats/messages', () => {
      messages = [question, reply];
      return { message: question, reply };
    });
    const corrected = listen<object>('post', '/replies/r1/correct', () => ({
      message: question,
      reply,
    }));
    const { user, container } = renderSignedIn('/');
    await user.type(await screen.findByLabelText('Ask anything'), 'Sort out my week{Enter}');
    expect(await screen.findByText(/Sent to 2 assistants/)).toHaveTextContent(
      'Calendar assistant, Email assistant',
    );
    expect(sent).toMatchObject([{ assistant: 'auto', chat_id: null, text: 'Sort out my week' }]);

    await user.click(button('Why?'));
    expect(screen.getByText(/It is about a message/)).toBeInTheDocument();
    await expectAccessible(container);
    await user.selectOptions(screen.getByLabelText('The right assistant'), 'personal');
    await user.click(button('Send to this one'));
    expect(await screen.findByText(/Lumi remembers this/)).toBeInTheDocument();
    expect(corrected).toMatchObject([{ assistant: 'personal' }]);
  });

  test('it says so when nobody fits', async () => {
    const nobody = { done: 'Nobody', title: 'Book a taxi', detail: '', record_id: null, day: '' };
    messages = [
      message('m1', { role: 'user', text: 'Book a taxi', assistant: '' }),
      message('r1', { text: 'Nobody can do this.', actions: [{ ...nobody, record_kind: 'nobody' }] } as Partial<Message>), // prettier-ignore
    ];
    renderSignedIn('/chat?id=c1');
    expect(await screen.findByText('No assistant fits this request.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Create an assistant' })).toHaveAttribute(
      'href',
      '/assistants?new=assistant',
    );
  });

  test('a message that was not sent stays in the box', async () => {
    listen('post', '/chats/messages', () => errorAnswer(422, 'invalid_request', 'Not possible.'));
    const { user } = renderSignedIn('/');
    await user.click(await findButton('Sort out my week'));
    await user.click(button('Go'));
    expect(await screen.findByText('Your message was not sent.')).toBeInTheDocument();
    expect(screen.getByLabelText('Ask anything')).toHaveValue('Sort out my week');
  });
});

describe('assistants and tools', () => {
  const tool: ToolSet = {
    id: 'invoice',
    kind: 'plugin',
    title: 'Invoice checker',
    about: 'Checks invoices',
    where: 'D:\\Plugins\\invoice',
    mode: 'ask',
    is_on: true,
    standing: 'ask',
    why: '',
    tools: [{ name: 'check', about: 'Checks one', is_reading: true, fields: {}, needed: [] }],
    had_orders: false,
    needs_look: false,
  };
  let state: Extensions;

  beforeEach(() => {
    state = {
      ...builtIn,
      tools: [tool],
      corrections: [
        { id: 'k1', words: 'my week', wrong: 'email', assistant: 'calendar', created_at: TIME },
      ],
    };
    server.use(
      http.get(EXTENSIONS_URL, () => HttpResponse.json(state)),
      http.get(`${API}/folders`, () => HttpResponse.json({ folders: [] })),
    );
  });

  test('an own assistant gets a purpose, what it may see and its tools', async () => {
    const sent = listen<{ record: object }>('post', '/records', ({ record }) => ({
      record: { ...saved, id: 'o1', ...record },
    }));
    const { user, container } = renderSignedIn('/assistants?new=assistant');
    await user.type(await screen.findByLabelText(/^Name/), 'Weekly planner');
    await user.type(screen.getByLabelText(/^What is it for/), 'Plans my week');
    await user.click(screen.getByLabelText('Calendar'));
    await user.click(screen.getByLabelText('Invoice checker'));
    await expectAccessible(container);
    await user.click(button('Create'));
    expect(await screen.findByText(/Your assistant is ready/)).toBeInTheDocument();
    expect(sent[0]?.record).toMatchObject({
      kind: 'assistant',
      title: 'Weekly planner',
      areas: ['calendar'],
      can_write: false,
      tools: ['invoice'],
    });
  });

  test('a tool shows what it may do, and a changed one must be looked at', async () => {
    const changes = listen('patch', '/tools/invoice', () => tool);
    const { user } = renderSignedIn('/assistants');
    expect(await screen.findByText('Asks first')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('What Invoice checker may do'), 'read');
    await waitFor(() => expect(changes).toEqual([{ mode: 'read' }]));

    state = {
      ...state,
      tools: [{ ...tool, needs_look: true, standing: 'off', why: 'It was changed.' }],
    };
    const looks = listen('post', '/tools/invoice/look', () => tool);
    await user.click(screen.getByRole('switch', { name: 'Invoice checker is on' }));
    await user.click(await findButton('Take over the change'));
    await waitFor(() => expect(looks).toHaveLength(1));
  });

  test('a refused plug-in says why, and a correction can be forgotten', async () => {
    listen('post', '/plugins', () => errorAnswer(422, 'refused', 'There is no plugin.json.'));
    const forgotten = listen('delete', '/corrections/k1', () => null);
    const { user } = renderSignedIn('/assistants');
    await user.click(await findButton('Add plug-in'));
    const dialog = within(screen.getByRole('dialog'));
    await user.type(dialog.getByLabelText(/^Folder of the plug-in/), 'D:\\Nothing');
    await user.click(dialog.getByRole('button', { name: 'Add plug-in' }));
    expect(await dialog.findByText(/There is no plugin.json/)).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Cancel' }));
    await user.click(button('Forget “my week”'));
    await waitFor(() => expect(forgotten).toHaveLength(1));
  });
});

const options: FlowOptions = {
  assistants: builtIn.names,
  actions: [
    {
      name: 'add_task',
      title: 'Add a task',
      fields: [{ name: 'title', label: 'Title', is_needed: true, hint: '' }],
      gives: 'the task',
    },
  ],
  tools: [],
  tests: { is: 'is', is_not: 'is not', contains: 'contains', is_empty: 'is empty', not_empty: 'is not empty', more: 'is more than', less: 'is less than' }, // prettier-ignore
};
const run: FlowRun = {
  id: 'run-1',
  workflow_id: 'w1',
  title: 'Weekly recap',
  version: 1,
  trigger: { kind: 'hand' },
  is_dry: false,
  status: 'done',
  problem: '',
  value: '',
  undone: [],
  left: [],
  usd: '0.00',
  created_at: TIME,
  finished_at: TIME,
};
const item: FlowItem = {
  id: 'w1',
  title: 'Weekly recap',
  description: '',
  version: 2,
  updated_at: TIME,
  steps: 2,
  is_tested: true,
  problem: '',
  triggers: [],
  next_at: null,
  last_run: null,
};

describe('workflows', () => {
  let workflow: Workflow;
  let check: Partial<FlowCheck>;
  let checked: Workflow[];

  beforeEach(() => {
    workflow = flow([task('one', 'First'), task('two', 'Second')]);
    check = {};
    server.use(
      http.get(`${API}/workflows`, () => HttpResponse.json({ workflows: [item] })),
      http.get(`${API}/workflows/options`, () => HttpResponse.json(options)),
      http.get(`${API}/records/w1`, () => HttpResponse.json({ record: workflow })),
    );
    checked = listen<{ workflow: Workflow }>('post', '/workflows/check', () => ({
      problems: [],
      sentences: [],
      triggers: [],
      is_tested: false,
      ...check,
    })) as unknown as Workflow[];
  });

  const node = (name: RegExp) =>
    within(screen.getByRole('group', { name: 'Steps of the workflow' })).getByRole('button', {
      name,
    });

  test('are put together with the keyboard alone', async () => {
    const { user, container } = renderSignedIn('/workflows/edit?id=w1');
    await screen.findByRole('group', { name: 'Steps of the workflow' });
    node(/Trigger/).focus();
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(node(/^2 Action/)).toHaveFocus();
    await user.keyboard('{Alt>}{ArrowUp}{/Alt}');
    await waitFor(() => expect(node(/^1 Action/)).toHaveTextContent('Second'));
    expect(screen.getByText('Moved. It is step 1 now')).toBeInTheDocument();
    await waitFor(() => expect(node(/^1 Action/)).toHaveFocus());
    await user.keyboard('{Delete}');
    expect(screen.queryByText(/Second/)).not.toBeInTheDocument();
    await user.keyboard('{Control>}z{/Control}');
    expect(node(/Second/)).toBeInTheDocument();
    await user.keyboard('{Control>}y{/Control}');
    expect(screen.queryByText(/Second/)).not.toBeInTheDocument();
    await user.click(button('Condition'));
    expect(await screen.findByRole('region', { name: /Condition$/ })).toBeInTheDocument();
    await waitFor(() => expect(checked.length).toBeGreaterThan(1)); // By itself, after a moment
    await expectAccessible(container);
  });

  test('a problem leads to its step and field, and stops the simulation', async () => {
    check = {
      problems: [{ text: 'The title is empty.', step: 'two', field: 'title', is_warning: false }],
    };
    const { user } = renderSignedIn('/workflows/edit?id=w1');
    await user.click(await findButton(/Step 2:\s*The title is empty/));
    expect(screen.getByRole('region', { name: 'Step 2, Action' })).toBeInTheDocument();
    expect(node(/^2 Action.*has a problem/)).toBeInTheDocument();
    expect(button('Simulate')).toBeDisabled();
  });

  test('a save is a named version, and never hides the work of another window', async () => {
    let isFirst = true;
    const saves = listen<{ base_version: number; changes: Partial<Workflow>; remark: string }>(
      'patch',
      '/records/w1',
      ({ changes }) => {
        if (isFirst) {
          isFirst = false;
          return HttpResponse.json(
            {
              error: {
                code: 'changed_elsewhere',
                message: 'Changed meanwhile.',
                fields: [],
                run_id: 'r',
                conflict: { base: workflow, theirs: { ...workflow, version: 2 } },
              },
            },
            { status: 409 },
          );
        }
        workflow = { ...workflow, ...changes, version: 3 };
        return { record: workflow };
      },
    );
    const { user } = renderSignedIn('/workflows/edit?id=w1');
    await user.type(await screen.findByLabelText('Name of the workflow'), ' new');
    await user.keyboard('{Control>}s{/Control}');
    await user.type(await screen.findByLabelText(/Name of this version/), 'Better name');
    await user.click(button('Save'));
    await user.click(await findButton('Save mine on top'));
    expect(await screen.findByText('Version 3 is saved')).toBeInTheDocument();
    expect(saves.map(({ base_version: base }) => base)).toEqual([1, 2]);
    expect(saves[1]).toMatchObject({
      remark: 'Better name',
      changes: { title: 'Weekly recap new' },
    });
    expect(button('Save version')).toBeDisabled();
  });

  test('a sentence becomes a draft that is looked at first', async () => {
    const draft = { ...workflow, id: 'w9', title: 'From a sentence' };
    listen('post', '/workflows/describe', () => ({ workflow: draft, problems: [] }));
    const { user, container } = renderSignedIn('/workflows');
    expect(await screen.findByRole('link', { name: 'Weekly recap' })).toBeInTheDocument();
    await expectAccessible(container);
    await user.type(screen.getByLabelText(/Say what Lumi should do/), 'Every Friday');
    await user.click(button('Make a draft'));
    expect(await screen.findByLabelText('Name of the workflow')).toHaveValue('From a sentence');
    expect(screen.getByText(/Not saved yet/)).toBeInTheDocument();
  });

  test('the history compares, restores, and shows a run that asks and is undone', async () => {
    workflow = { ...workflow, version: 2 };
    const question = { id: 'op-1', who: 'workflow', title: 'Send it?', detail: '', lines: ['Then: Add a task'], deed: 'approve', asked: '', chat_id: '', rule: '', why: 'It asks here.', risk: 'low', status: 'waiting', problem: '', record_id: null, can_undo: false, created_at: TIME, expires_at: null, decided_at: null } as unknown as Operation; // prettier-ignore
    const step = { key: 'one', step: 'one', depth: 0, round: 0, title: 'Add a task', status: 'done', tries: 1, problem: '', value: 'First', cards: [], ms: 5, model: '', usd: '0.00' }; // prettier-ignore
    let shown = { run: { ...run, status: 'asking' }, steps: [step], asks: [question], can_undo: false, can_resume: false } as OpenFlowRun; // prettier-ignore
    server.use(
      http.get(`${API}/records/w1/versions`, () =>
        HttpResponse.json({
          versions: [2, 1].map((number) => ({
            number,
            saved_at: TIME,
            author: 'user',
            remark: number === 2 ? 'Moved' : '',
          })),
        }),
      ),
      http.get(`${API}/workflows/w1/compare`, () =>
        HttpResponse.json({
          items: [
            { change: 'changed', what: 'trigger', title: 'Trigger', before: 'Every Friday', after: 'Every Thursday', step: '' }, // prettier-ignore
          ],
        }),
      ),
      http.get(`${API}/workflow-runs`, () =>
        HttpResponse.json({ runs: [shown.run], has_more: false }),
      ),
      http.get(`${API}/workflow-runs/run-1`, () => HttpResponse.json(shown)),
      http.get(`${API}/approvals`, () => HttpResponse.json({ items: [question] })),
    );
    const restores = listen('post', '/records/w1/versions/1/restore', () => ({
      record: { ...workflow, version: 3 },
    }));
    const undos = listen('post', '/workflow-runs/run-1/undo', () => {
      shown = {
        ...shown,
        can_undo: false,
        run: { ...run, status: 'undone', undone: ['Add a task'] },
      };
      return shown.run;
    });
    const { user, container } = renderSignedIn('/workflows/history?id=w1');
    const changes = await screen.findByRole('list', { name: 'Differences' });
    expect(changes).toHaveTextContent('Before: Every Friday');
    expect(changes).toHaveTextContent('After: Every Thursday');
    await expectAccessible(container);
    await user.click(button('Restore v1'));
    await waitFor(() => expect(restores).toMatchObject([{ base_version: 2 }]));

    const table = await screen.findByRole('table');
    await user.click(within(table).getByRole('button'));
    const dialog = within(await screen.findByRole('dialog', { name: 'Run' }));
    expect(await dialog.findByText('Send it?')).toBeInTheDocument();
    shown = { ...shown, run, asks: [], can_undo: true };
    await user.click(await dialog.findByRole('button', { name: 'Undo what it did' }));
    expect(await dialog.findByText(/Taken back: Add a task/)).toBeInTheDocument();
    expect(undos).toHaveLength(1);
  });
});
