import { screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { expect, test } from 'vitest';
import type { Task } from '@/types/api';
import { alpha, makeTask, RECORDS_URL, startRecords } from './records';
import { errorAnswer, HEALTH_URL, server } from './server';
import { renderSignedIn } from './signedIn';

const budget = makeTask('t-1', {
  title: 'Send budget',
  priority: 'high',
  project_id: alpha.id,
  due: '2020-03-03',
});
const flight = makeTask('t-2', {
  title: 'Book flight',
  due: { at: '2099-03-03T17:00:00+05:30', zone: 'Asia/Kolkata' },
});

const rowOf = (title: string) => screen.getByRole('button', { name: title }).closest('tr');
const button = (name: string) => screen.getByRole('button', { name });

async function openTasks(path = '/tasks') {
  const backend = startRecords([budget, flight, alpha]);
  const view = renderSignedIn(path);
  await screen.findByRole('table');
  return { ...view, ...backend };
}

test('shows each task and the totals', async () => {
  await openTasks();

  expect(screen.getByText('2 tasks · 2 open')).toBeInTheDocument();
  await waitFor(() => expect(rowOf('Send budget')).toHaveTextContent(/Alpha.*2020.*Overdue.*High/));
  expect(rowOf('Book flight')).not.toHaveTextContent('Overdue');
  expect(screen.getByText('1–2 of 2')).toBeInTheDocument();
});

test('the backend does the search, filters, sorting and paging', async () => {
  const { user, log } = await openTasks();

  await user.type(screen.getByLabelText('Search tasks'), 'flight');
  await waitFor(() => expect(screen.queryByText('Send budget')).not.toBeInTheDocument());
  expect(screen.getByText('Book flight').tagName).toBe('MARK');
  expect(log.lists.at(-1)?.toString()).toContain('q=flight&sort=best');
  expect(log.lists.filter((query) => query.get('q'))).toHaveLength(1); // Not one per letter

  await user.click(button('Clear'));
  expect(screen.getByLabelText('Search tasks')).toHaveValue('');
  await user.click(button('Due today'));
  await user.selectOptions(screen.getByLabelText('Sort by'), 'Priority, high to low');
  await waitFor(() => expect(log.lists.at(-1)?.get('sort')).toBe('priority'));
  expect(log.lists.at(-1)?.get('due')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(log.lists.at(-1)?.get('zone')).toBeTruthy();
});

test('pages can be turned, and an empty last page is left by itself', async () => {
  startRecords(Array.from({ length: 21 }, (_, n) => makeTask(`t-${n}`, { title: `Task ${n}` })));
  const { user } = renderSignedIn('/tasks');
  await user.click(await screen.findByRole('button', { name: 'Next page' }));

  expect(await screen.findByText('21–21 of 21')).toBeInTheDocument();
  await user.click(await screen.findByRole('button', { name: 'Task 20' }));
  await user.click(await screen.findByRole('button', { name: 'Delete' }));
  await user.click(button('Move to trash'));
  expect(await screen.findByText('1–20 of 20')).toBeInTheDocument();
});

test('a new task is checked first and then saved', async () => {
  const { user, log } = await openTasks();
  await user.click(button('New task'));
  expect(screen.getByLabelText(/^Title/)).toHaveFocus();

  await user.type(screen.getByLabelText('Time (optional)'), '17:00');
  await user.click(button('Save'));
  expect(await screen.findByText('Enter a title')).toBeInTheDocument();
  expect(screen.getByText('Choose a date for this time')).toBeInTheDocument();
  expect(log.saves).toEqual([]);

  await user.type(screen.getByLabelText(/^Title/), 'Call plumber');
  await user.type(screen.getByLabelText('Due date'), '2026-03-12');
  await user.selectOptions(screen.getByLabelText('Time zone'), 'Europe/Zurich');
  await user.click(button('Save'));

  expect(await screen.findByText('Task saved')).toBeInTheDocument();
  expect(log.saves[0]?.record).toEqual({
    kind: 'task',
    title: 'Call plumber',
    due: { at: '2026-03-12T16:00:00.000Z', zone: 'Europe/Zurich' },
  });
  expect(await screen.findByRole('dialog', { name: 'Edit task' })).toBeInTheDocument();
});

test('only changed fields are sent, with the version the user started from', async () => {
  const { user, log } = await openTasks();
  await user.click(button('Book flight'));
  expect(await screen.findByLabelText('Due date')).toHaveValue('2099-03-03');
  expect(screen.getByLabelText('Time (optional)')).toHaveValue('17:00');
  expect(button('Save')).toBeDisabled();

  await user.selectOptions(screen.getByLabelText('Priority'), 'Low');
  await user.click(button('Save'));

  await waitFor(() => expect(log.saves).toHaveLength(1));
  expect(log.saves[0]).toMatchObject({ base_version: 1, changes: { priority: 'low' } });
  expect(await screen.findByText(/^Version 2/)).toBeInTheDocument();
});

test('a lost answer is sent again with the same id, so nothing is doubled', async () => {
  const { user, log, records } = await openTasks();
  let isFirst = true;
  server.use(
    http.post(RECORDS_URL, async ({ request }) => {
      if (!isFirst) return undefined; // The normal answer below takes over.
      isFirst = false;
      const { save_id: id } = (await request.clone().json()) as { save_id: string };
      records.set(id, makeTask(id, { title: 'Saved once' }));
      return HttpResponse.error();
    }),
  );
  await user.click(button('New task'));
  await user.type(screen.getByLabelText(/^Title/), 'Saved once');
  await user.click(button('Save'));

  expect(await screen.findByText(/^Retrying 2 of 3/)).toBeInTheDocument();
  expect(await screen.findByText('Task saved')).toBeInTheDocument();
  expect([...records.values()].filter(({ title }) => title === 'Saved once')).toHaveLength(1);
  expect(log.saves).toHaveLength(1);
});

test('typed text survives closing and is discarded only with Cancel', async () => {
  const { user, unmount } = await openTasks();
  await user.click(button('Send budget'));
  await user.type(await screen.findByLabelText('Notes'), 'Ask Rohan');
  await user.keyboard('{Escape}');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(button('Send budget')).toHaveFocus();
  unmount(); // As after a reload

  renderSignedIn('/tasks?task=t-1');
  expect(await screen.findByText(/^Your unsaved changes are back/)).toBeInTheDocument();
  expect(screen.getByLabelText('Notes')).toHaveValue('Ask Rohan');
  await user.click(button('Cancel'));
  await user.click(button('Send budget'));
  expect(await screen.findByLabelText('Notes')).toHaveValue('');
});

test('two changes to one field are decided by the user', async () => {
  const { user, log } = await openTasks();
  const theirs: Task = { ...budget, version: 2, title: 'Their title' };
  await user.click(button('Send budget'));
  await user.type(await screen.findByLabelText(/^Title/), ' now');
  server.use(
    http.patch(
      `${RECORDS_URL}/t-1`,
      () =>
        HttpResponse.json(
          {
            error: {
              code: 'changed_elsewhere',
              message: 'Nothing was saved.',
              fields: [],
              run_id: null,
              conflict: {
                mine: budget,
                theirs,
                fields: ['title'],
                combined: null,
                lines_to_check: [],
              },
            },
          },
          { status: 409 },
        ),
      { once: true },
    ),
  );
  await user.click(button('Save'));

  expect(await screen.findByText('This changed somewhere else.')).toBeInTheDocument();
  expect(screen.getByLabelText(/^Title/)).toHaveValue('Send budget now');
  await user.click(button('Keep mine'));
  await waitFor(() => expect(log.saves).toHaveLength(1));
  expect(log.saves[0]).toMatchObject({ base_version: 2, changes: { title: 'Send budget now' } });
});

test('a task can be ticked off, deleted and brought back', async () => {
  const { user, log } = await openTasks();
  await user.click(screen.getByLabelText('Done: Send budget'));
  await waitFor(() => expect(screen.getByLabelText('Done: Send budget')).toBeChecked());
  expect(log.saves[0]?.changes).toEqual({ status: 'done' });

  await user.click(button('Send budget'));
  await user.click(await screen.findByRole('button', { name: 'Delete' }));
  const question = screen.getByRole('dialog', { name: 'Delete “Send budget”?' });
  expect(within(question).getByRole('button', { name: 'Cancel' })).toHaveFocus();
  await user.click(button('Move to trash'));
  await waitFor(() => expect(screen.queryByLabelText('Done: Send budget')).not.toBeInTheDocument());
  await user.click(button('Undo'));
  expect(await screen.findByLabelText('Done: Send budget')).toBeInTheDocument();
});

test('projects can be added, renamed and deleted', async () => {
  const { user, log } = await openTasks();
  await user.click(button('Projects'));
  await user.type(screen.getByLabelText('Name of the new project'), 'Beacon{Enter}');
  expect(await screen.findByLabelText('Name of Beacon')).toBeInTheDocument();

  const name = screen.getByLabelText('Name of Alpha');
  await user.clear(name);
  await user.type(name, 'Alpha 2{Enter}');
  await waitFor(() => expect(log.saves.at(-1)?.changes).toEqual({ title: 'Alpha 2' }));
  await user.click(await screen.findByRole('button', { name: 'Delete Alpha 2' }));
  expect(await screen.findByText(/Its tasks \(3\) are not deleted/)).toBeInTheDocument();
});

test('an empty list, no matches and an error each say what to do', async () => {
  startRecords([]);
  const { user } = renderSignedIn('/tasks');
  expect(await screen.findByText('No tasks yet')).toBeInTheDocument();
  await user.type(screen.getByLabelText('Search tasks'), 'x');
  expect(await screen.findByText('No matches for “x”')).toBeInTheDocument();

  server.use(http.get(RECORDS_URL, () => errorAnswer(500, 'internal', 'database is locked.')));
  await user.type(screen.getByLabelText('Search tasks'), 'y');
  expect(await screen.findByText(/could not be updated/)).toBeInTheDocument();
});

test('a list that never loaded offers to try again', async () => {
  server.use(http.get(RECORDS_URL, () => errorAnswer(500, 'internal', 'database is locked.')));
  const { user } = renderSignedIn('/tasks');
  expect(await screen.findByText(/database is locked\. Nothing was changed\./)).toBeInTheDocument();
  startRecords([budget]);
  await user.click(button('Try again'));
  expect(await screen.findByRole('table')).toBeInTheDocument();
});

test('without the backend, the last list stays and nothing can be saved', async () => {
  const { user } = await openTasks();
  server.use(http.get(HEALTH_URL, () => HttpResponse.error()));
  await user.click(screen.getByRole('button', { name: /^Connected/ }));
  await user.click(button('Check now'));
  await user.click(button('Check now'));

  expect(await screen.findByText(/^Showing the last list from/)).toBeInTheDocument();
  expect(screen.getByLabelText('Done: Send budget')).toBeDisabled();
});

test('coming back to the window shows what changed elsewhere', async () => {
  const { records } = await openTasks();
  const later = new Date(Date.now() + 60_000).toISOString();
  records.set('t-3', makeTask('t-3', { updated_at: later }));
  records.delete('t-1');
  records.delete('t-2');
  window.dispatchEvent(new Event('focus'));
  expect(await screen.findByText('t-3')).toBeInTheDocument();
});

test('has no accessibility problems', async () => {
  const { container, user } = await openTasks();
  await user.click(button('Send budget'));
  await screen.findByLabelText('Notes');

  const { violations } = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false } },
  });

  expect(violations.map(({ id }) => id)).toEqual([]);
});
