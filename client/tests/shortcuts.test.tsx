import { screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http } from 'msw';
import { expect, test } from 'vitest';
import { makeNote, makeTask, RECORDS_URL, startRecords } from './records';
import { BACKEND, errorAnswer, server } from './server';
import { renderSignedIn } from './signedIn';

const budget = makeTask('t-1', { title: 'Send budget' });
const old = makeTask('t-2', { title: 'Finished long ago', status: 'done' });
const plan = makeNote('n-1', { title: 'Budget plan' });

const button = (name: string | RegExp) => screen.getByRole('button', { name });

async function open(path: string) {
  const backend = startRecords([budget, old, plan]);
  const view = renderSignedIn(path);
  await screen.findByRole('button', { name: /^Connected/ });
  return { ...view, ...backend };
}

async function problems(container: Element) {
  const rules = { 'color-contrast': { enabled: false } };
  return (await axe.run(container, { rules })).violations.map(({ id }) => id);
}

test('the trash shows when an item is removed for good, and brings it back', async () => {
  const { user, records, trash, container } = await open('/trash');
  trash.set('gone', makeTask('gone', { title: 'Call dentist' }));
  trash.set('note', makeNote('note', { title: '' }));
  window.dispatchEvent(new Event('focus'));

  const row = (await screen.findByText('Call dentist')).closest('li');
  expect(row).toHaveTextContent(/Deleted: .*2 Jan|Jan 2/);
  expect(row).toHaveTextContent('Removed for good');
  expect(screen.getByText('Untitled note')).toBeInTheDocument();
  expect(screen.getByText(/removed for good after 30 days/)).toBeInTheDocument();
  expect(await problems(container)).toEqual([]);

  await user.click(button('Restore Call dentist'));
  expect(await screen.findByText('“Call dentist” is back')).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByText('Call dentist')).not.toBeInTheDocument());
  expect(screen.getByRole('heading', { name: 'Deleted items' })).toHaveFocus();
  expect(records.has('gone')).toBe(true);
});

test('the trash lists what goes there soon, and says when it is empty', async () => {
  await open('/trash');
  expect(await screen.findByText('The trash is empty')).toBeInTheDocument();
  const soon = screen.getByRole('region', { name: 'Going to the trash soon' });
  expect(within(soon).getByRole('link', { name: 'Open Finished long ago' })).toHaveAttribute(
    'href',
    '/tasks?task=t-2',
  );
});

test('a failed restore keeps the item', async () => {
  const { user, trash } = await open('/trash');
  trash.set('gone', makeTask('gone', { title: 'Call dentist' }));
  window.dispatchEvent(new Event('focus'));
  server.use(
    http.post(`${RECORDS_URL}/gone/restore`, () => errorAnswer(404, 'not_found', 'Gone.')),
  );
  await user.click(await screen.findByRole('button', { name: 'Restore Call dentist' }));
  expect(await screen.findByText(/^Not restored\./)).toBeInTheDocument();
  expect(screen.getByText('Call dentist')).toBeInTheDocument();
});

test('a trash that never loaded can be tried again', async () => {
  startRecords([]);
  server.use(http.get(`${BACKEND}/api/v1/trash`, () => errorAnswer(500, 'internal', 'Oh no.')));
  const { user } = renderSignedIn('/trash');
  expect(await screen.findByText('Could not load the trash')).toBeInTheDocument();
  startRecords([]);
  await user.click(button('Try again'));
  expect(await screen.findByText('The trash is empty')).toBeInTheDocument();
});

test('Ctrl+K reaches a screen with the keyboard alone', async () => {
  const { user, container } = await open('/');
  await user.keyboard('{Control>}k{/Control}');
  const box = screen.getByRole('combobox');
  expect(box).toHaveFocus();
  expect(await problems(container)).toEqual([]);

  await user.keyboard('{ArrowUp}{ArrowDown}{ArrowDown}{ArrowDown}'); // Up from the first goes to the last.
  expect(screen.getByRole('option', { selected: true })).toHaveTextContent('Tasks');
  expect(box).toHaveAttribute(
    'aria-activedescendant',
    screen.getByRole('option', { selected: true }).id,
  );
  await user.keyboard('{Enter}');
  await waitFor(() => expect(document.title).toBe('Tasks · Lumi'));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('the quick menu finds tasks and notes, and says when there is nothing', async () => {
  const { user, log } = await open('/');
  await user.click(button(/^Search/));
  await user.keyboard('budget');
  expect(await screen.findByRole('option', { name: /Send budget/i })).toBeInTheDocument();
  expect(log.lists.filter((query) => query.get('q'))).toHaveLength(2); // Tasks and notes, once each and not per letter
  await user.click(await screen.findByRole('option', { name: /Budget plan/i }));
  expect(await screen.findByLabelText('Title')).toHaveValue('Budget plan');

  await user.keyboard('{Control>}k{/Control}');
  await user.keyboard('zzz');
  expect(await screen.findByText('No matches for “zzz”')).toBeInTheDocument();
  await user.keyboard('{Enter}{Escape}');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('the quick menu makes a new note and a new task', async () => {
  const { user, log } = await open('/');
  await user.keyboard('{Control>}k{/Control}new note{Enter}');
  expect(await screen.findByLabelText('Text')).toBeInTheDocument();
  expect(log.saves).toHaveLength(1);

  await user.keyboard('{Control>}k{/Control}new task{Enter}');
  expect(await screen.findByRole('dialog', { name: 'New task' })).toBeInTheDocument();
});

test('single keys work outside text boxes only, and can be turned off', async () => {
  const { user, container } = await open('/tasks');
  const search = await screen.findByLabelText('Search tasks');
  await user.keyboard('/');
  expect(search).toHaveFocus();
  await user.keyboard('n?/');
  expect(search).toHaveValue('n?/');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

  await user.click(document.body);
  await user.keyboard('?');
  expect(screen.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument();
  expect(await problems(container)).toEqual([]);
  await user.click(screen.getByLabelText(/^Use the single keys/));
  await user.keyboard('{Escape}n');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  await user.keyboard('{Control>}k{/Control}shortcuts{Enter}');
  await user.click(screen.getByLabelText(/^Use the single keys/));
  await user.keyboard('{Escape}n');
  expect(await screen.findByRole('dialog', { name: 'New task' })).toBeInTheDocument();
});

test('no shortcut covers a window that waits for an answer', async () => {
  const { user } = await open('/tasks');
  await user.click(await screen.findByRole('button', { name: 'Projects' }));
  await user.keyboard('{Control>}k{/Control}');
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  expect(screen.getByRole('dialog')).toHaveAccessibleName('Projects');
});
