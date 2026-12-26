import { expect, test } from 'vitest';
import { connectionSchema, parseSignInLink } from '@/utils/connection';

const { address, token } = connectionSchema.shape;

test.each([
  ['127.0.0.1:8000', 'http://127.0.0.1:8000'],
  [' http://LOCALHOST:8000/ ', 'http://localhost:8000'],
  ['127.0.0.1:08000', 'http://127.0.0.1:8000'],
])('accepts %s', (typed, expected) => {
  expect(address.parse(typed)).toBe(expected);
});

test.each([
  ['', 'Enter the address'],
  ['127.0.0.1', 'Add the port'],
  ['localhost:99999', 'between 1 and 65535'],
  ['localhost:0', 'between 1 and 65535'],
  ['example.com:8000', 'on this computer'],
  ['127.0.0.1:8000@example.com:80', 'on this computer'],
  ['http://127.0.0.1.example.com:8000', 'on this computer'],
  ['http://user:pass@127.0.0.1:8000', 'on this computer'],
  ['127.0.0.1:8000/docs', 'on this computer'],
])('refuses the address "%s"', (typed, message) => {
  expect(address.safeParse(typed).error?.issues[0]?.message).toContain(message);
});

test.each([
  ['', 'Enter your access token'],
  ['   ', 'Enter your access token'],
  ['abc ', 'space at the end'],
  [' abc', 'space at the start'],
  ['ab c', 'unusual character'],
  ['ab\u200bc', 'unusual character'],
  ['LUMI_API_TOKEN=abc', 'only the part after'],
])('explains what is wrong with the token "%s"', (typed, message) => {
  expect(token.safeParse(typed).error?.issues[0]?.message).toContain(message);
});

test('reads a sign-in link only if it leads to this computer', () => {
  const code = 'abc.def-1_2';

  expect(parseSignInLink(`#backend=127.0.0.1%3A8000&code=${code}`)).toEqual({
    address: 'http://127.0.0.1:8000',
    code,
  });
  expect(parseSignInLink(`#backend=example.com%3A8000&code=${code}`)).toBeNull();
  expect(parseSignInLink('#backend=127.0.0.1%3A8000')).toBeNull();
  expect(parseSignInLink('')).toBeNull();
});
