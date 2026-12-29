import { act, screen, waitFor } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type { Message, ReplyEnd } from '@/types/work';
import { BACKEND, errorAnswer, linesAnswer, server } from './server';
import { renderSignedIn } from './signedIn';

const CHATS = `${BACKEND}/api/v1/chats`;
const REPLIES = `${BACKEND}/api/v1/replies`;
const TIME = '2026-01-01T09:00:00Z';

const makeMessage = (id: string, role: Message['role'], text: string, state: ReplyEnd) =>
  ({
    kind: 'message',
    id,
    version: 1,
    created_at: TIME,
    updated_at: TIME,
    conversation_id: 'c1',
    role,
    text,
    state,
  }) satisfies Message;

const question = makeMessage('m1', 'user', 'What is due?', 'complete');
let messages: Message[];
let writing: string | null;
let sent: { save_id: string; chat_id: string | null; text: string }[];

beforeEach(() => {
  messages = [];
  writing = null;
  sent = [];
  server.use(
    http.get(CHATS, () =>
      HttpResponse.json({ chats: [{ id: 'c1', title: 'Due work', used_at: TIME }], total: 1 }),
    ),
    http.get(`${CHATS}/c1/messages`, () =>
      HttpResponse.json({ title: 'Due work', messages, has_more: false, writing }),
    ),
    http.post(`${CHATS}/messages`, async ({ request }) => {
      const body = (await request.json()) as (typeof sent)[0];
      sent.push(body);
      const message = makeMessage(body.save_id, 'user', body.text, 'complete');
      const reply = makeMessage('r1', 'assistant', '', 'incomplete');
      messages = [message, reply];
      writing = 'r1';
      return HttpResponse.json({ message, reply });
    }),
  );
});

/** Shows a chat with a reply that is saved with this text and end. */
function openChat(text: string, state: ReplyEnd) {
  messages = [question, makeMessage('r1', 'assistant', text, state)];
  return renderSignedIn('/chat?id=c1');
}

function finish(text: string) {
  messages = messages.map((item) =>
    item.id === 'r1' ? { ...item, text, state: 'complete' as const } : item,
  );
  writing = null;
}

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const reply = () => screen.findByRole('article', { name: 'Lumi' });

describe('writing', () => {
  test('a message is sent with Enter, and the reply appears piece by piece', async () => {
    let feed: ReadableStreamDefaultController<Uint8Array> | undefined;
    server.use(
      http.get(
        `${REPLIES}/r1`,
        () =>
          new HttpResponse(new ReadableStream({ start: (controller) => void (feed = controller) })),
      ),
    );
    const write = (line: object) =>
      act(() => feed?.enqueue(new TextEncoder().encode(`${JSON.stringify(line)}\n`)));
    const { user } = renderSignedIn('/chat');
    const box = await screen.findByLabelText('Message');
    await user.type(box, 'Hello{Shift>}{Enter}{/Shift}Lumi');
    expect(sent).toEqual([]);
    await user.keyboard('{Enter}');
    await waitFor(() => expect(feed).toBeDefined());
    expect(sent).toMatchObject([{ chat_id: null, text: 'Hello\nLumi' }]);

    write({ at: 4, text: 'Two ', end: null });
    await waitFor(async () => expect(await reply()).toHaveTextContent('Two'));
    expect(await reply()).toHaveAttribute('aria-busy', 'true');
    // The next message can be typed, but not sent yet.
    await user.type(screen.getByLabelText('Message'), 'And then?{Enter}');
    expect(sent).toHaveLength(1);
    expect(button('Stop')).toBeEnabled();

    finish('Two tasks');
    write({ at: 9, text: 'tasks', end: 'complete' });
    feed?.close();
    await waitFor(async () => expect(await reply()).toHaveAttribute('aria-busy', 'false'));
    expect(await reply()).toHaveTextContent('Two tasks');
    expect(await screen.findByRole('button', { name: 'Send' })).toBeEnabled();
    expect(screen.getByLabelText('Message')).toHaveValue('And then?');
  });

  test('a message that was not sent keeps its text and can be sent again', async () => {
    let isBroken = true;
    server.use(
      http.post(`${CHATS}/messages`, async ({ request }) => {
        if (!isBroken) return undefined;
        sent.push((await request.clone().json()) as (typeof sent)[0]);
        return errorAnswer(422, 'invalid_request', 'This was not possible.');
      }),
      http.get(`${REPLIES}/r1`, () => {
        finish('Done');
        return linesAnswer([{ at: 4, text: 'Done', end: 'complete' }], true);
      }),
    );
    const { user } = renderSignedIn('/chat');
    await user.type(await screen.findByLabelText('Message'), 'Hello{Enter}');
    expect(await screen.findByText('Your message was not sent.')).toBeInTheDocument();
    expect(screen.getByRole('article', { name: 'You' })).toHaveTextContent('Hello');
    isBroken = false;
    await user.click(button('Send again'));
    await waitFor(async () => expect(await reply()).toHaveTextContent('Done'));
    expect(new Set(sent.map(({ save_id: id }) => id)).size).toBe(1); // Never written twice
  });

  test('stop asks the backend, and the reply says that it was stopped', async () => {
    writing = 'r1';
    let stops = 0;
    server.use(
      http.get(`${REPLIES}/r1`, () => linesAnswer([{ at: 4, text: 'Half', end: null }])),
      http.post(`${REPLIES}/r1/stop`, () => {
        stops += 1;
        messages = [question, makeMessage('r1', 'assistant', 'Half', 'stopped')];
        writing = null;
        return HttpResponse.json(messages[1]);
      }),
    );
    const { user } = openChat('', 'incomplete');
    await waitFor(async () => expect(await reply()).toHaveTextContent('Half'));
    await user.click(button('Stop'));
    expect(await screen.findByText('Stopped by you')).toBeInTheDocument();
    expect(stops).toBe(1);
    expect(button('Continue')).toBeEnabled();
  });
});

describe('a broken connection', () => {
  test('the reply goes on after the last word, without repeating any', async () => {
    writing = 'r1';
    const starts: (string | null)[] = [];
    server.use(
      http.get(`${REPLIES}/r1`, ({ request }) => {
        starts.push(new URL(request.url).searchParams.get('start'));
        if (starts.length === 1) return linesAnswer([{ at: 5, text: 'One 😀', end: null }], true);
        finish('One 😀 two');
        return linesAnswer([{ at: 9, text: ' two', end: 'complete' }], true);
      }),
    );
    openChat('', 'incomplete');
    expect(await screen.findByText(/no text was repeated/)).toBeInTheDocument();
    expect(await reply()).toHaveTextContent('One 😀 two');
    expect(starts).toEqual(['0', '5']); // Counted by the backend, so an emoji is one letter.
  });

  test('a reply that was cut off says so, and can go on', async () => {
    let wanted: unknown;
    server.use(
      http.post(`${REPLIES}/r1/continue`, async ({ request }) => {
        wanted = await request.json();
        writing = 'r1';
        return HttpResponse.json(messages[1]);
      }),
      http.get(`${REPLIES}/r1`, () => {
        finish('Half and whole');
        return linesAnswer([{ at: 14, text: 'Half and whole', end: 'complete' }], true);
      }),
    );
    const { user, container } = openChat('Half', 'incomplete');
    expect(await screen.findByText(/It is incomplete/)).toBeInTheDocument();
    const rules = { 'color-contrast': { enabled: false } }; // Needs a real browser.
    expect((await axe.run(container, { rules })).violations).toEqual([]);
    await user.click(button('Continue from here'));
    await waitFor(async () => expect(await reply()).toHaveTextContent('Half and whole'));
    expect(wanted).toEqual({ from_start: false });
    expect(screen.queryByText(/It is incomplete/)).not.toBeInTheDocument();
  });
});

describe('reading', () => {
  test('text is never run as code', async () => {
    openChat('<img src=x onerror="alert(1)"><b>bold</b>', 'complete');
    expect(await reply()).toHaveTextContent('<b>bold</b>');
    expect((await reply()).querySelector('img, b')).toBeNull();
  });

  test('a very long reply is folded, and opens on demand', async () => {
    const { user } = openChat(`${'word '.repeat(1_000)}END`, 'complete');
    expect(await reply()).not.toHaveTextContent('END');
    await user.click(button(/^Show more/));
    expect(await reply()).toHaveTextContent('END');
  });

  test('a chat that is gone says so', async () => {
    server.use(
      http.get(`${CHATS}/c1/messages`, () => errorAnswer(404, 'not_found', 'This chat is gone.')),
    );
    renderSignedIn('/chat?id=c1');
    expect(await screen.findByText('Could not load this chat')).toBeInTheDocument();
  });
});
