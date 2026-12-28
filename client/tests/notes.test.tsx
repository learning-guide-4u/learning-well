import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { expect, test, vi } from 'vitest';
import { SearchBox } from '@/components/molecules/SearchBox/SearchBox';
import { WindowedList } from '@/components/molecules/WindowedList/WindowedList';
import type { Conflict, LumiRecord, Note } from '@/types/api';
import { compareNotes } from '@/utils/compare';
import { makeNote, RECORDS_URL, startRecords } from './records';
import { errorAnswer, server } from './server';
import { renderSignedIn } from './signedIn';

const plan = makeNote('n-1', { title: 'Cutover plan', text: 'Freeze at 21:30.', tags: ['alpha'] });
const train = makeNote('n-2', { title: 'Train notes', text: 'Ask Ahmed.', pinned: true });

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const text = () => screen.findByLabelText('Text');
/** Autosave waits one second after the last key. */
const SOON = { timeout: 4_000 };

async function openNotes(path = '/notes', records: LumiRecord[] = [plan, train]) {
  const backend = startRecords(records);
  const view = renderSignedIn(path);
  await screen.findByRole('list', { name: 'Notes' });
  return { ...view, ...backend };
}

test('the backend does the search, the filter and the sorting', async () => {
  const { user, log } = await openNotes();
  expect(await screen.findByRole('radio', { name: 'pinned 1' })).toBeInTheDocument();

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Title, A to Z');
  await waitFor(() => expect(log.lists.some((query) => query.get('sort') === 'title')).toBe(true));
  await user.click(screen.getByRole('radio', { name: 'pinned 1' }));
  await waitFor(() => expect(screen.queryByText('Cutover plan')).not.toBeInTheDocument());

  await user.click(screen.getByRole('radio', { name: 'all 2' }));
  await user.type(screen.getByLabelText('Search notes'), 'cutover');
  expect(await screen.findByText('1 result for “cutover”')).toBeInTheDocument();
  expect(screen.getByText('Cutover plan').tagName).toBe('MARK');
  await user.click(screen.getByLabelText('Also search older versions'));
  await waitFor(() => expect(log.lists.at(-1)?.get('old_versions')).toBe('true'));
});

test('a new note is saved by itself, once, after a pause', async () => {
  const { user, log } = await openNotes();
  await user.click(button('New note'));
  await user.type(await screen.findByLabelText('Title'), 'Ideas');
  await user.type(screen.getByLabelText('Tags'), 'home, garden, home');
  await user.type(await text(), 'Plant beans');
  expect(screen.getByText('Not saved yet')).toBeInTheDocument();

  expect(await screen.findByText('Saved', {}, SOON)).toBeInTheDocument();
  expect(log.saves).toHaveLength(2); // Making the note, and one save for all the typing
  expect(log.saves[1]).toMatchObject({
    base_version: 1,
    changes: { title: 'Ideas', tags: ['home', 'garden'], text: 'Plant beans' },
  });
});

test('leaving a note saves it at once', async () => {
  const { user, log } = await openNotes('/notes?note=n-1');
  await user.type(await text(), ' Call Rohan.');
  await user.click(button(/^Train notes/));
  await waitFor(() => expect(log.saves).toHaveLength(1), { timeout: 700 });
  expect(log.saves[0]?.changes).toEqual({ text: 'Freeze at 21:30. Call Rohan.' });
});

test('a weak connection is tried again with the same id', async () => {
  const { user, log } = await openNotes('/notes?note=n-1');
  const ids: string[] = [];
  server.use(
    http.patch(`${RECORDS_URL}/n-1`, async ({ request }) => {
      ids.push(((await request.clone().json()) as { save_id: string }).save_id);
      return ids.length === 1 ? HttpResponse.error() : undefined;
    }),
  );
  await user.type(await text(), '!');
  expect(await screen.findByText('Retrying 2 of 3', {}, SOON)).toBeInTheDocument();
  expect(await screen.findByText('Saved', {}, SOON)).toBeInTheDocument();
  expect(ids).toHaveLength(2);
  expect(new Set(ids).size).toBe(1);
  expect(log.saves).toHaveLength(1);
});

test('text that cannot be saved is kept, also after a reload', async () => {
  const { user, unmount } = await openNotes('/notes?note=n-1');
  server.use(
    http.patch(`${RECORDS_URL}/n-1`, () => errorAnswer(422, 'invalid', 'The disk is full.')),
  );
  await user.type(await text(), ' Keep me.');
  expect(await screen.findByText(/Your text is kept here/, {}, SOON)).toBeInTheDocument();
  expect(screen.getByText('Not saved')).toBeInTheDocument();
  unmount();

  const { log } = startRecords([plan, train]);
  renderSignedIn('/notes?note=n-1');
  expect(await text()).toHaveValue('Freeze at 21:30. Keep me.');
  await waitFor(() => expect(log.saves).toHaveLength(1), SOON);
});

test.each([
  ['Keep mine', { text: 'Mine.' }],
  ['Take theirs', null],
  ['Combine', { text: 'Theirs.\nMine.' }],
])('a change from elsewhere: %s', async (choice, changes) => {
  const { user, log, records } = await openNotes('/notes?note=n-1');
  const theirs: Note = { ...plan, version: 2, text: 'Theirs.', title: 'Their title' };
  const conflict: Conflict = {
    mine: { ...plan, text: 'Mine.' },
    theirs,
    fields: ['text'],
    combined: { ...theirs, text: 'Theirs.\nMine.' },
    lines_to_check: [2],
  };
  const error = { code: 'changed_elsewhere', message: 'x', fields: [], run_id: null, conflict };
  server.use(
    http.patch(
      `${RECORDS_URL}/n-1`,
      () => {
        records.set('n-1', theirs);
        return HttpResponse.json({ error }, { status: 409 });
      },
      { once: true },
    ),
  );
  fireEvent.change(await text(), { target: { value: 'Mine.' } });

  const name = 'This note changed somewhere else';
  const dialog = await screen.findByRole('dialog', { name }, SOON);
  expect(within(dialog).getByText(/1 line to check/)).toBeInTheDocument();
  await user.click(button(choice));

  expect(await screen.findByText('Saved', {}, SOON)).toBeInTheDocument();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  // The title was changed only elsewhere, so it is never lost.
  expect(screen.getByLabelText('Title')).toHaveValue('Their title');
  expect(await text()).toHaveValue(changes?.text ?? 'Theirs.');
  expect(log.saves).toHaveLength(changes ? 1 : 0);
  if (changes) expect(log.saves[0]).toMatchObject({ base_version: 2, changes });
});

test('two versions can be compared, and an old one restored as a new version', async () => {
  const { user, records } = await openNotes('/notes?note=n-1');
  await user.type(await text(), '\nCall Rohan.');
  expect(await screen.findByText('Saved', {}, SOON)).toBeInTheDocument();
  await user.click(button('History'));

  expect(await screen.findByText('+1 added · −0 removed')).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: /added:.*Call Rohan/ })).toBeInTheDocument();
  await user.click(button('Restore v1'));

  expect(await screen.findByText('Version 1 is back, as version 3')).toBeInTheDocument();
  expect(await text()).toHaveValue('Freeze at 21:30.');
  expect(records.get('n-1')?.version).toBe(3);
});

test('a note can be pinned, deleted and brought back', async () => {
  const { user, log } = await openNotes('/notes?note=n-1');
  await user.click(await screen.findByRole('button', { name: 'Pin' }));
  expect(await screen.findByRole('button', { name: 'Unpin' })).toBeInTheDocument();
  expect(log.saves[0]?.changes).toEqual({ pinned: true });

  await user.click(button('Delete note'));
  await user.click(button('Move to trash'));
  await waitFor(() => expect(screen.queryByText('Cutover plan')).not.toBeInTheDocument());
  await waitFor(() => expect(screen.queryByLabelText('Text')).not.toBeInTheDocument());
  await user.click(button('Undo'));
  expect(await screen.findByText('Cutover plan')).toBeInTheDocument();
});

test('has no accessibility problems', async () => {
  const { container, user } = await openNotes('/notes?note=n-1');
  const problems = async () => {
    const rules = { 'color-contrast': { enabled: false } };
    return (await axe.run(container, { rules })).violations.map(({ id }) => id);
  };
  await text();
  expect(await problems()).toEqual([]);
  await user.click(button('History'));
  await screen.findByText('There is no earlier version in this list.');
  expect(await problems()).toEqual([]);
});

test('a list of 10,000 rows draws only a few, and the keyboard reaches all', () => {
  const onOpen = vi.fn();
  render(
    <WindowedList
      label="Notes"
      count={10_000}
      rowHeight={84}
      isActive={() => false}
      onOpen={onOpen}
      renderRow={(index) => `Row ${index + 1}`}
    />,
  );
  expect(screen.getAllByRole('listitem').length).toBeLessThan(25);
  expect(screen.getByRole('list')).toHaveStyle({ height: '840000px' });

  const first = button('Row 1');
  first.focus();
  fireEvent.keyDown(first, { key: 'End' });
  expect(button('Row 10000')).toHaveFocus();
  expect(button('Row 10000').closest('li')).toHaveAttribute('aria-posinset', '10000');
  fireEvent.keyDown(button('Row 10000'), { key: 'ArrowUp' });
  expect(button('Row 9999')).toHaveFocus();
  fireEvent.click(button('Row 9999'));
  expect(onOpen).toHaveBeenCalledWith(9_998);
  expect(screen.getAllByRole('listitem').length).toBeLessThan(25);
});

test('fast typing in a search box is never overwritten by an older value', () => {
  const box = (value: string) => <SearchBox label="Search" value={value} onChange={vi.fn()} />;
  const { rerender } = render(box(''));
  const input = screen.getByLabelText('Search');
  fireEvent.change(input, { target: { value: 'cu' } });
  fireEvent.change(input, { target: { value: 'cut' } });
  rerender(box('cu')); // The address is one letter behind.
  expect(input).toHaveValue('cut');
  rerender(box('cut'));
  rerender(box('')); // "Clear"
  expect(input).toHaveValue('');
});

test('a comparison puts a replaced line beside the new one', () => {
  const before = makeNote('n', { text: 'one\ntwo\nthree' });
  const after = makeNote('n', { text: 'one\n2\nthree\nfour' });
  const { lines, added, removed } = compareNotes(before, after);
  expect([added, removed]).toEqual([2, 1]);
  expect(lines.filter(({ isSame }) => !isSame)).toEqual([
    { old: 'two', new: '2', isSame: false },
    { old: null, new: 'four', isSame: false },
  ]);
});
