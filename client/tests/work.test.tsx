import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type { Job, JobPage, Reminder, ReminderItem, Upload } from '@/types/work';
import { localZone } from '@/utils/dates';
import { explainJob, firstDay, repeatName, showLength, timeLeft, toRepeat } from '@/utils/work';
import { RECORDS_URL } from './records';
import { BACKEND, errorAnswer, JOBS_URL, linesAnswer, LIVE_URL, noJobs, server } from './server';
import { renderSignedIn } from './signedIn';

const UPLOADS = `${BACKEND}/api/v1/uploads`;
const NOW = Date.parse('2026-01-05T10:00:00Z');
const RULES = { 'color-contrast': { enabled: false } }; // Needs a real browser.

const makeJob = (id: string, more: Partial<Job> = {}): Job => ({
  id,
  kind: 'import',
  title: id,
  priority: 'medium',
  status: 'waiting',
  waits_for: '',
  due_at: '2026-01-05T09:00:00Z',
  next_try_at: '2026-01-05T09:00:00Z',
  tries: 0,
  most_tries: 5,
  done: 0,
  total: 0,
  note: '',
  missed: '',
  times: 1,
  reminder_id: null,
  started_at: null,
  finished_at: null,
  ...more,
});

const makeReminder = (id: string, more: Partial<Reminder> = {}): Reminder => ({
  kind: 'reminder',
  id,
  version: 1,
  created_at: '2026-01-01T09:00:00Z',
  updated_at: '2026-01-01T09:00:00Z',
  title: id,
  what: 'reminder',
  start: { at: '2199-01-01T09:00:00Z', zone: localZone() },
  repeat: null,
  missed: 'late',
  is_on: true,
  ...more,
});

const makeUpload = (id: string, more: Partial<Upload> = {}): Upload => ({
  id,
  name: `${id}.txt`,
  size: 10,
  received: 0,
  status: 'uploading',
  note: '',
  job: null,
  created_at: '2026-01-05T09:00:00Z',
  ...more,
});

let page: JobPage;
let reminders: ReminderItem[];
let uploads: Upload[];

beforeEach(() => {
  page = noJobs;
  reminders = [];
  uploads = [];
  server.use(
    http.get(JOBS_URL, () => HttpResponse.json(page)),
    http.get(`${BACKEND}/api/v1/reminders`, () => HttpResponse.json({ items: reminders })),
    http.get(UPLOADS, () => HttpResponse.json({ uploads })),
  );
});

const button = (name: string | RegExp) => screen.getByRole('button', { name });

describe('words for jobs', () => {
  test('a job explains why it is not finished', () => {
    const explain = (more: Partial<Job>) => explainJob(makeJob('a', more), NOW);
    expect(explain({ waits_for: 'place' })).toMatch('All places are in use');
    expect(explain({ waits_for: 'pause' })).toMatch('You paused');
    const next = '2026-01-05T10:00:40Z';
    expect(explain({ status: 'retrying', note: 'The disk is full.', next_try_at: next })).toBe(
      'The disk is full. Next try in 40 s.',
    );
    expect(explain({ status: 'failed', note: 'Bad file.', tries: 5 })).toBe(
      'Bad file. Gave up after 5 tries.',
    );
    expect(explain({ status: 'done', missed: 'merged', times: 3 })).toBe(
      '3 missed times became this one.',
    );
    expect(explain({ status: 'dropped', missed: 'dropped', times: 2 })).toMatch('2 times passed');
  });

  test('the time left is guessed only when there is something to go by', () => {
    const started = new Date(NOW - 10_000).toISOString();
    const job = makeJob('a', { status: 'running', started_at: started, done: 25, total: 100 });
    expect(timeLeft(job, NOW)).toBe('30 s left');
    expect(timeLeft({ ...job, done: 0 }, NOW)).toBeNull();
    expect(showLength(180_000)).toBe('about 3 min');
  });

  test('repeats are recognised, and weekdays never start on a weekend', () => {
    for (const name of ['', 'day', 'weekdays', 'month'] as const) {
      expect(repeatName(toRepeat(name))).toBe(name);
    }
    const unusual = toRepeat('week');
    expect(repeatName(unusual && { ...unusual, interval: 3 })).toBeNull();
    expect(firstDay('2026-01-03', 'weekdays')).toBe('2026-01-05'); // Saturday to Monday
    expect(firstDay('2026-01-04', 'weekdays')).toBe('2026-01-05');
    expect(firstDay('2026-01-03', 'week')).toBe('2026-01-03');
  });
});

describe('the Jobs screen', () => {
  test('shows progress and reasons, and can retry and cancel', async () => {
    const calls: string[] = [];
    page = {
      ...noJobs,
      jobs: [
        makeJob('Big', { status: 'running', done: 38, total: 100 }),
        makeJob('Bad', { status: 'failed', note: 'The file is broken.', tries: 5 }),
      ],
      total: 2,
      counts: { running: 1, failed: 1 },
      places_in_use: 1,
    };
    server.use(
      http.post(`${JOBS_URL}/:id/:action`, ({ params }) => {
        calls.push(`${params.action} ${params.id}`);
        return HttpResponse.json(makeJob(String(params.id)));
      }),
    );
    const { user, container } = renderSignedIn('/jobs');
    expect(await screen.findByText(/38%/)).toBeInTheDocument();
    expect(screen.getByText(/Gave up after 5 tries/)).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    await user.click(button('Retry Bad'));
    await user.click(button('Cancel Big'));
    await waitFor(() => expect(calls).toEqual(['retry Bad', 'cancel Big']));
  });

  test('new jobs can be paused', async () => {
    server.use(
      http.put(`${JOBS_URL}/paused`, async ({ request }) => {
        const { kinds } = (await request.json()) as { kinds: JobPage['paused'] };
        page = { ...page, paused: kinds };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderSignedIn('/jobs');
    await user.click(await screen.findByRole('button', { name: 'Pause new jobs' }));
    expect(await screen.findByText(/Reminders still ring/)).toBeInTheDocument();
    await user.click(button('Start new jobs again'));
    await waitFor(() => expect(screen.queryByText(/Reminders still ring/)).toBeNull());
  });

  test('the live feed moves the progress without loading the list again', async () => {
    const job = makeJob('Big', { status: 'running', done: 10, total: 100 });
    page = { ...noJobs, jobs: [job], total: 1, counts: { running: 1 } };
    let lists = 0;
    let sendNews = () => {};
    const isShown = new Promise<void>((resolve) => {
      sendNews = resolve;
    });
    server.use(
      http.get(JOBS_URL, () => {
        lists += 1;
        return HttpResponse.json(page);
      }),
      http.get(LIVE_URL, async () => {
        await isShown;
        return linesAnswer([{ about: 'job', item: { ...job, done: 60 } }]);
      }),
    );
    renderSignedIn('/jobs');
    expect(await screen.findByText(/10%/)).toBeInTheDocument();
    const before = lists;
    sendNews();
    expect(await screen.findByText(/60%/)).toBeInTheDocument();
    expect(lists).toBe(before);
  });
});

test('a reminder that rang shows on every screen until it is seen', async () => {
  page = { ...noJobs, unseen: [makeJob('Call Meera', { kind: 'reminder', status: 'done' })] };
  server.use(
    http.post(`${JOBS_URL}/:id/seen`, () => {
      page = noJobs;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const { user } = renderSignedIn('/settings');
  await user.click(await screen.findByRole('button', { name: 'Got it: Call Meera' }));
  await waitFor(() => expect(screen.queryByText('Call Meera')).not.toBeInTheDocument());
});

describe('reminders', () => {
  test('a new one is checked and saved', async () => {
    let saved: { record: Partial<Reminder> } | undefined;
    server.use(
      http.post(RECORDS_URL, async ({ request }) => {
        saved = (await request.json()) as typeof saved;
        reminders = [{ reminder: makeReminder('Water'), next_at: null, last: null }];
        return HttpResponse.json({ record: reminders[0]?.reminder });
      }),
    );
    const { user, container } = renderSignedIn('/reminders');
    await user.click(await screen.findByRole('button', { name: 'New reminder' }));
    const form = within(await screen.findByRole('dialog'));
    await user.click(form.getByRole('button', { name: 'Save' }));
    expect(form.getByText('Enter what to remind you of')).toBeInTheDocument();
    expect(form.getByLabelText(/Remind me to/)).toHaveFocus();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);

    await user.type(form.getByLabelText(/Remind me to/), 'Water');
    fireEvent.change(form.getByLabelText(/Day/), { target: { value: '2020-01-01' } });
    await user.click(form.getByRole('button', { name: 'Save' }));
    expect(form.getByText('This time has passed already')).toBeInTheDocument();
    expect(saved).toBeUndefined();

    fireEvent.change(form.getByLabelText(/Day/), { target: { value: '2199-01-05' } }); // A Saturday
    await user.selectOptions(form.getByLabelText('Repeat'), 'weekdays');
    await user.selectOptions(form.getByLabelText(/If Lumi was off/), 'merge');
    await user.click(form.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('button', { name: 'Water' })).toBeInTheDocument();
    expect(saved?.record).toMatchObject({ kind: 'reminder', title: 'Water', missed: 'merge' });
    expect(saved?.record.repeat?.weekdays).toHaveLength(5);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  test('a change made elsewhere is not lost without asking', async () => {
    reminders = [{ reminder: makeReminder('Water'), next_at: null, last: null }];
    const versions: number[] = [];
    server.use(
      http.patch(`${RECORDS_URL}/Water`, async ({ request }) => {
        const body = (await request.json()) as { base_version: number };
        versions.push(body.base_version);
        const reminder = makeReminder('Water', { version: 2 });
        reminders = [{ reminder, next_at: null, last: null }];
        return body.base_version === 1
          ? HttpResponse.json(
              {
                error: {
                  code: 'changed_elsewhere',
                  message: 'Someone else changed it.',
                  fields: [],
                  run_id: 'run-1',
                  conflict: { base: makeReminder('Water'), theirs: reminder, clashes: ['title'] },
                },
              },
              { status: 409 },
            )
          : HttpResponse.json({ record: reminder });
      }),
    );
    const { user } = renderSignedIn('/reminders');
    await user.click(await screen.findByRole('button', { name: 'Water' }));
    await user.click(button('Save'));
    await user.click(await screen.findByRole('button', { name: 'Save my version' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(versions).toEqual([1, 2]);
  });

  test('the briefing can be turned on, and shows its text', async () => {
    let saved: { record: Partial<Reminder> } | undefined;
    server.use(
      http.post(RECORDS_URL, async ({ request }) => {
        saved = (await request.json()) as typeof saved;
        const reminder = makeReminder('b', { what: 'briefing', repeat: toRepeat('day') });
        const last = makeJob('j', {
          kind: 'briefing',
          status: 'done',
          note: 'Two tasks are late.',
        });
        reminders = [{ reminder, next_at: null, last }];
        return HttpResponse.json({ record: reminder });
      }),
    );
    const { user } = renderSignedIn('/reminders');
    fireEvent.change(await screen.findByLabelText(/Every day at/), { target: { value: '06:15' } });
    await user.click(button('Turn on'));
    expect(await screen.findByText('Two tasks are late.')).toBeInTheDocument();
    expect(saved?.record).toMatchObject({
      what: 'briefing',
      is_on: true,
      repeat: { every: 'day' },
    });
    expect(button('Turn off')).toBeEnabled();
  });
});

describe('uploads', () => {
  /** A backend that takes files in pieces, as the real one does. */
  function takeFiles(refuse = false) {
    const starts: string[] = [];
    server.use(
      http.post(UPLOADS, async ({ request }) => {
        const { save_id: id, name, size } = (await request.json()) as Record<string, never>;
        if (refuse) return errorAnswer(422, 'invalid_request', 'Programs are not accepted.');
        const known = uploads.find((upload) => upload.name === name);
        if (known) return HttpResponse.json(known);
        uploads = [makeUpload(String(id), { name, size })];
        return HttpResponse.json(uploads[0]);
      }),
      http.put(`${UPLOADS}/:id/piece`, async ({ request }) => {
        starts.push(new URL(request.url).searchParams.get('start') ?? '');
        const { byteLength } = await request.arrayBuffer();
        const [upload] = uploads as [Upload];
        const received = upload.received + byteLength;
        const isWhole = received >= upload.size;
        const job = makeJob('i1', { status: 'done', note: '1 note was imported.' });
        uploads = [{ ...upload, received, ...(isWhole && { status: 'sent', job }) }];
        return HttpResponse.json(uploads[0]);
      }),
      http.delete(`${UPLOADS}/:id`, () => {
        uploads = [];
        return new HttpResponse(null, { status: 204 });
      }),
    );
    return starts;
  }

  test('a big file is sent in pieces, and the result can be dismissed', async () => {
    const starts = takeFiles();
    const { user, container } = renderSignedIn('/reminders');
    const file = new File([new Uint8Array(4_500_000)], 'notes.zip');
    await user.upload(await screen.findByTestId('files'), file);
    await waitFor(() => expect(starts).toEqual(['0', '2000000', '4000000']));
    // Without news from the feed, the list is loaded again when the window gets the focus.
    fireEvent.focus(window);
    expect(await screen.findByText('1 note was imported.')).toBeInTheDocument();
    expect((await axe.run(container, { rules: RULES })).violations).toEqual([]);
    await user.click(button('Dismiss notes.zip'));
    await waitFor(() => expect(screen.queryByText('notes.zip')).not.toBeInTheDocument());
  });

  test('an interrupted upload goes on where it was when the same file is added', async () => {
    const starts = takeFiles();
    uploads = [makeUpload('u1', { name: 'plan.txt', size: 10, received: 6 })];
    const { user } = renderSignedIn('/reminders');
    expect(await screen.findByText(/interrupted at 60%/)).toBeInTheDocument();
    await user.upload(screen.getByTestId('files'), new File(['0123456789'], 'plan.txt'));
    await waitFor(() => expect(starts).toEqual(['6']));
    expect(uploads[0]).toMatchObject({ received: 10, status: 'sent' });
  });

  test('a refused file says why, and can be taken off the list', async () => {
    takeFiles(true);
    const { user } = renderSignedIn('/reminders');
    const box = await screen.findByTestId('files');
    fireEvent.change(box, { target: { files: [new File(['MZ'], 'setup.exe')] } });
    expect(await screen.findByText('Programs are not accepted.')).toBeInTheDocument();
    await user.click(button('Dismiss setup.exe'));
    await waitFor(() => expect(screen.queryByText('setup.exe')).not.toBeInTheDocument());
  });
});
