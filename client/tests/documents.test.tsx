import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type {
  Answer,
  Contradiction,
  Documents,
  IndexedFolder,
  IndexRun,
  Quality,
  Source,
} from '@/types/documents';
import { folderOf, linkToFile } from '@/utils/files';
import { BACKEND, errorAnswer, server } from './server';
import { renderSignedIn } from './signedIn';

const DOCUMENTS = `${BACKEND}/api/v1/documents`;
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.
const TIME = '2026-01-02T09:00:00Z';

const run: IndexRun = {
  is_repair: false,
  started_at: TIME,
  finished_at: TIME,
  done: 214,
  total: 214,
  changed: 3,
  unchanged: 205,
  moved: 0,
  removed: 0,
  failed: 6,
  other: 0,
  resumed_from: 0,
};

const makeFolder = (more: Partial<IndexedFolder> = {}): IndexedFolder => ({
  id: 'folder-1',
  path: 'D:\\Research',
  state: 'ready',
  files: 214,
  failed: 6,
  passages: 1200,
  without_meaning: 0,
  job_id: null,
  run,
  ...more,
});

const makeDocuments = (more: Partial<Documents> = {}): Documents => ({
  folders: [makeFolder()],
  problems: [],
  has_meaning: true,
  ...more,
});

const makeSource = (number: number, name: string): Source => ({
  number,
  passage: {
    key: `key-${name}`,
    name,
    path: `D:\\Research\\${name}`,
    folder: 'Research',
    place: 'page 2',
    heading: '',
    kind: 'pdf',
    changed_at: TIME,
  },
  quote: [
    { text: 'The budget is ', is_match: false },
    { text: '42,000', is_match: true },
  ],
  marked: 'budget 42,000',
  why: 'It is newer.',
  score: 0.8,
  parts: {},
  copies: [],
});

const conflict: Contradiction = {
  id: 'conflict-1',
  topic: 'Alpha total budget',
  sides: ['old.docx', 'new.xlsx'].map((name, index) => ({
    name,
    path: `D:\\Research\\${name}`,
    place: 'page 1',
    quote: `Budget ${index}`,
    value: String(index),
    changed_at: `2026-01-0${index + 1}T09:00:00Z`,
    passage: `key-${name}`,
  })),
  found_by: 'answering',
  found_at: TIME,
  status: 'open',
  choice: null,
};

const makeAnswer = (more: Partial<Answer> = {}): Answer => ({
  status: 'answered',
  text: 'The budget is 42,000 [1]. See also [9].',
  missing: '',
  sources: [makeSource(1, 'budget.pdf'), makeSource(0, 'other.md')],
  ranking: 'Found by keyword and by meaning.',
  contradictions: [],
  unproven: [],
  guarded: [],
  problem: '',
  files: 214,
  unread: 0,
  ...more,
});

const emptyQuality: Quality = { questions: [], runs: [], month_change: null };
const button = (name: string | RegExp) => screen.getByRole('button', { name });

/** Remembers what was sent with each change. */
function listen(method: 'post' | 'put' | 'patch' | 'delete', path: string, answer?: object) {
  const sent: unknown[] = [];
  server.use(
    http[method](`${DOCUMENTS}${path}`, async ({ request }) => {
      const text = await request.text();
      sent.push(text ? JSON.parse(text) : null);
      return answer ? HttpResponse.json(answer) : new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

const show = (documents: Documents) =>
  server.use(http.get(DOCUMENTS, () => HttpResponse.json(documents)));

beforeEach(() => {
  show(makeDocuments());
  server.use(
    http.get(`${DOCUMENTS}/contradictions`, () => HttpResponse.json({ contradictions: [] })),
    http.get(`${DOCUMENTS}/quality`, () => HttpResponse.json(emptyQuality)),
    http.get(`${DOCUMENTS}/passages/:key`, () =>
      HttpResponse.json({
        passage: makeSource(1, 'budget.pdf').passage,
        before: 'Text before',
        parts: makeSource(1, 'budget.pdf').quote,
        after: 'Text after',
      }),
    ),
    http.get(`${BACKEND}/api/v1/folders`, () =>
      HttpResponse.json({
        folders: [
          { id: 'a', path: 'D:\\Research', can_write: false, added_at: TIME, is_there: true },
        ],
      }),
    ),
  );
});

describe('documents', () => {
  test('shows the folders, the last run and what could not be read', async () => {
    const problems = Array.from({ length: 6 }, (_, index) => ({
      path: `D:\\Research\\scan${index}.pdf`,
      name: `scan${index}.pdf`,
      problem: 'scanned image, no text',
      is_partly: false,
    }));
    show(makeDocuments({ problems }));
    const { container } = renderSignedIn('/documents');
    expect(await screen.findByText('Up to date')).toBeVisible();
    expect(screen.getByText('Changed (re-indexed)').nextSibling).toHaveTextContent('3');
    expect(screen.queryByText('scan5.pdf')).toBeNull();
    fireEvent.click(button('Show all 6'));
    expect(screen.getByText('scan5.pdf')).toBeVisible();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
  });

  test('shows the progress, and that nothing was lost after an interruption', async () => {
    const now = { ...run, finished_at: null, done: 128, resumed_from: 128 };
    show(makeDocuments({ folders: [makeFolder({ state: 'indexing', job_id: 'j', run: now })] }));
    renderSignedIn('/documents');
    expect(await screen.findByRole('progressbar')).toHaveValue(128);
    expect(screen.getByText(/went on from file 128 of 214/)).toBeVisible();
    expect(button('Re-index D:\\Research')).toBeDisabled();
  });

  test('repairs an index, and explains how to search by meaning', async () => {
    show(makeDocuments({ folders: [makeFolder({ state: 'damaged' })], has_meaning: false }));
    const sent = listen('post', '/folders/folder-1/runs', { job_id: 'j' });
    renderSignedIn('/documents');
    expect(await screen.findByText('Needs repair')).toBeVisible();
    expect(screen.getByText('python -m app get-model')).toBeVisible();
    fireEvent.click(button(/^Repair index of/));
    await waitFor(() => expect(sent).toEqual([{ repair: true }]));
  });

  test('adds a folder inside an allowed one, and takes one out again', async () => {
    const added = listen('post', '/folders', { job_id: 'j' });
    const removed = listen('delete', '/folders/folder-1');
    renderSignedIn('/documents');
    fireEvent.click(await screen.findByRole('button', { name: 'Add folder to index' }));
    const dialog = screen.getByRole('dialog');
    await within(dialog).findByRole('option', { name: 'D:\\Research' });
    fireEvent.change(within(dialog).getByLabelText(/^Only a folder inside/), {
      target: { value: '\\2026\\ ' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Start indexing' }));
    await waitFor(() => expect(added).toEqual([{ path: 'D:\\Research\\2026' }]));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    fireEvent.click(button(/out of the index$/));
    await waitFor(() => expect(removed).toHaveLength(1));
    expect(await screen.findByText(/Your files are untouched/)).toBeVisible();
  });

  test('finds the folder of a file, and opens only files that Lumi can show', () => {
    expect(folderOf('D:\\Work\\a.txt')).toBe('D:\\Work');
    expect(linkToFile('D:\\a b\\plan.md')).toBe('/files?path=D%3A%5Ca+b&file=D%3A%5Ca+b%5Cplan.md');
    expect(linkToFile('D:\\a\\scan.pdf')).toBe('/files?path=D%3A%5Ca');
  });
});

describe('answers', () => {
  async function ask(answer: Partial<Answer> = {}) {
    const sent = listen('post', '/ask', makeAnswer(answer));
    const view = renderSignedIn('/ask');
    const box = await screen.findByRole('textbox', { name: 'Your question' });
    fireEvent.change(box, { target: { value: ' What is the budget? ' } });
    fireEvent.change(screen.getByLabelText('Kind of files'), { target: { value: 'pdf' } });
    fireEvent.click(button('Ask'));
    await screen.findByRole('heading', { name: 'What is the budget?' });
    return { ...view, sent };
  }

  test('shows an answer, and opens a source with the match marked', async () => {
    const { container, sent } = await ask();
    expect(sent).toMatchObject([{ question: 'What is the budget?', kinds: ['pdf'], since: null }]);
    expect(screen.getByRole('heading', { name: 'Sources · 1 used' })).toBeVisible();
    expect(screen.getByText(/See also \[9\]/)).toBeVisible(); // There is no source 9.
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    fireEvent.click(button('Open source 1, budget.pdf'));
    const dialog = await screen.findByRole('dialog', { name: 'budget.pdf' });
    expect(within(dialog).getByText('42,000').tagName).toBe('MARK');
    expect(within(dialog).getByText('Text before')).toBeVisible();
  });

  test('says clearly that it found nothing, and keeps the question for the tests', async () => {
    const saved = listen('put', '/quality/questions');
    await ask({ status: 'not_found', text: '', sources: [] });
    expect(screen.getByText('I could not find this in your documents.')).toBeVisible();
    fireEvent.click(button(/there is no answer/));
    await waitFor(() => expect(saved).toMatchObject([{ file: '', text: '' }]));
    expect(await screen.findByText(/as one that has no answer/)).toBeVisible();
  });

  test('warns about gaps, numbers without a source and contradictions', async () => {
    const decided = listen('patch', '/contradictions/conflict-1');
    await ask({
      status: 'partly',
      missing: 'The year is not there.',
      unproven: ['99'],
      contradictions: [conflict],
    });
    expect(screen.getByText(/only a part of the answer. The year is not there/)).toBeVisible();
    expect(screen.getByText(/Check 99 yourself/)).toBeVisible();
    const card = screen.getByRole('article', { name: 'Contradiction: Alpha total budget' });
    expect(within(card).getByText(/· newest/).parentElement).toHaveTextContent('new.xlsx');
    fireEvent.click(within(card).getByRole('button', { name: 'Mark B as correct' }));
    await waitFor(() => expect(decided).toEqual([{ status: 'settled', choice: 1 }]));
  });

  test('shows the passages if no model can answer, and an error if nothing can', async () => {
    await ask({ status: 'passages', text: '', problem: 'There is no key.' });
    expect(screen.getByText(/There is no key/)).toBeVisible();
    server.use(http.post(`${DOCUMENTS}/ask`, () => errorAnswer(422, 'invalid', 'Too hard.')));
    fireEvent.click(button('Ask'));
    expect(await screen.findByText('The question was not answered')).toBeVisible();
    expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveValue(
      ' What is the budget? ',
    );
  });

  test('opens a source by its address, as the chat does', async () => {
    renderSignedIn('/ask?passage=key-1');
    const dialog = await screen.findByRole('dialog', { name: 'budget.pdf' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  test('leads to the documents screen if no folder is indexed', async () => {
    show(makeDocuments({ folders: [] }));
    renderSignedIn('/ask');
    expect(await screen.findByText('Lumi does not know any document yet')).toBeVisible();
    expect(button('Ask')).toBeDisabled();
  });
});

describe('contradictions and quality', () => {
  const quality: Quality = {
    questions: [
      { id: 'q1', question: 'Who?', file: 'team.md', text: '', place: 1 },
      { id: 'q2', question: 'Why?', file: '', text: '', place: 0 },
    ],
    runs: [0.7, 0.78].map((score, index) => ({
      id: `run-${index}`,
      made_at: TIME,
      score,
      found: 1,
      asked: 2,
      method: `way ${index}`,
      is_new_method: index === 1,
      change: index ? 0.08 : null,
    })),
    month_change: null,
  };

  test('shows both sides and the score over time, also as a table', async () => {
    server.use(
      http.get(`${DOCUMENTS}/contradictions`, () =>
        HttpResponse.json({
          contradictions: [conflict, { ...conflict, id: 'c2', status: 'ignored' }],
        }),
      ),
      http.get(`${DOCUMENTS}/quality`, () => HttpResponse.json(quality)),
    );
    const { container } = renderSignedIn('/quality');
    const card = await screen.findByRole('article', { name: /Alpha total budget/ });
    expect(within(card).getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByText(/▲ 0.08 since the last run/)).toBeVisible();
    expect(screen.getByText(/changed in run 2/)).toBeVisible();
    expect(screen.getByRole('row', { name: /Why\?.*Has no answer.*No/ })).toBeVisible();
    fireEvent.click(screen.getByText('Show all runs as a table'));
    expect(screen.getByRole('row', { name: /2 ·.*0.78.*1 of 2.*way 1/ })).toBeVisible();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    fireEvent.click(screen.getByRole('radio', { name: 'Decided (1)' }));
    expect(await screen.findByText('Ignored by you')).toBeVisible();
  });

  test('adds a question, changes the set and runs it', async () => {
    server.use(http.get(`${DOCUMENTS}/quality`, () => HttpResponse.json(quality)));
    const saved = listen('put', '/quality/questions');
    const removed = listen('delete', '/quality/questions/q1');
    const runs = listen('post', '/quality/runs', quality);
    renderSignedIn('/quality');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a question' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(within(dialog).getByText('Enter a question.')).toBeVisible();
    fireEvent.change(within(dialog).getByLabelText(/^Question/), { target: { value: 'When?' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(saved).toMatchObject([{ question: 'When?', file: '', text: '' }]));
    fireEvent.click(button('Remove “Who?”'));
    await waitFor(() => expect(removed).toHaveLength(1));
    fireEvent.click(button('Run my question set'));
    await waitFor(() => expect(runs).toHaveLength(1));
  });
});
