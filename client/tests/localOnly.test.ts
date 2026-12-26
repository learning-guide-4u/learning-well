import { globSync, readFileSync } from 'node:fs';
import { expect, test } from 'vitest';

const files = globSync(['index.html', 'src/**/*.{ts,tsx,scss,css,svg}']).map((path) => ({
  path: path.replaceAll('\\', '/'),
  text: readFileSync(path, 'utf-8'),
}));

/** Not requests: the name of the SVG format, and addresses on this computer. */
const ALLOWED = /^http:\/\/(?:www\.w3\.org\/|127\.0\.0\.1\b|localhost\b)/;

test('no source file contains an outside address', () => {
  expect(files.length).toBeGreaterThan(100);

  const outside = files.flatMap(({ path, text }) =>
    [...text.matchAll(/(?:https?:)?\/\/[a-z0-9-]+\.[a-z0-9.-]+[^\s'"`)]*/gi)]
      .filter(([address]) => !ALLOWED.test(address))
      .map(([address]) => `${path}: ${address}`),
  );

  expect(outside).toEqual([]);
});

test('only the API layer can send requests', () => {
  const senders = files
    .filter(({ text }) =>
      /\bfetch\(|XMLHttpRequest|WebSocket\(|EventSource\(|sendBeacon/.test(text),
    )
    .map(({ path }) => path);

  expect(senders).toEqual(['src/api/request.ts']);
});
