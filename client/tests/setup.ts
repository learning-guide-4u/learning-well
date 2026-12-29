import { Blob as NodeBlob, File as NodeFile } from 'node:buffer';
import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect } from 'vitest';
import { BACKEND, server } from './server';

// The first test of a file also loads its screen, which takes long on a busy computer.
configure({ asyncUtilTimeout: 10_000 });

// The test browser has no light or dark mode of its own.
window.matchMedia = (query) =>
  Object.assign(new EventTarget(), { matches: false, media: query }) as MediaQueryList;

// The files of the test browser cannot be sent. Those of Node can, with the request of Node.
const NodeRequest: unknown = Object.getPrototypeOf(Request);
Object.assign(globalThis, { Blob: NodeBlob, File: NodeFile, Request: NodeRequest });

// The test browser cannot open a dialog. This is enough to show what is inside.
HTMLDialogElement.prototype.show = function show() {
  this.open = true;
};
HTMLDialogElement.prototype.showModal = HTMLDialogElement.prototype.show;
HTMLDialogElement.prototype.close = function close() {
  this.open = false;
};

const requested: string[] = [];

beforeAll(() => {
  // A call without a prepared answer fails instead of reaching the network.
  server.listen({ onUnhandledFrame: 'error' });
  server.events.on('request:start', ({ request }) => {
    requested.push(new URL(request.url).origin);
  });
});

/** After every test: the app must have called no address other than its own backend. */
afterEach(() => {
  cleanup();
  server.resetHandlers();
  sessionStorage.clear();
  localStorage.clear();
  const origins = new Set(requested.splice(0));
  expect([...origins].filter((origin) => origin !== BACKEND)).toEqual([]);
});

afterAll(() => server.close());
