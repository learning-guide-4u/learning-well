// Fails if the first screen loads too much code. Run "npm.cmd run build" first.
import { readdirSync, readFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';

const LIMITS_KB = { start: 350, screen: 60 }; // As sent, which means compressed.

const dist = new URL('../dist/', import.meta.url);
const sizeOf = (name) => gzipSync(readFileSync(new URL(name, dist))).length / 1000;
const page = readFileSync(new URL('index.html', dist), 'utf8');
const first = [...page.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map(([, name]) => name);
const others = readdirSync(new URL('assets/', dist))
  .filter((name) => name.endsWith('.js') && !first.includes(`assets/${name}`))
  .map((name) => [name, sizeOf(`assets/${name}`)])
  .sort(([, a], [, b]) => b - a);

const start = first.reduce((sum, name) => sum + sizeOf(name), 0);
const [largest, size] = others[0] ?? ['none', 0];
console.log(`Start: ${start.toFixed(0)} kB of ${LIMITS_KB.start} kB allowed.`);
console.log(
  `Largest screen: ${size.toFixed(0)} kB of ${LIMITS_KB.screen} kB allowed (${largest}).`,
);
if (!first.length || start > LIMITS_KB.start || size > LIMITS_KB.screen) {
  console.error('Too large. Load the new code only on the screen that needs it, with lazy().');
  process.exitCode = 1;
}
