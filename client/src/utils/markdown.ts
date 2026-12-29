/**
 * Reads the Markdown that language models write. The result is plain data, never HTML, so nothing in
 * it can run. Whatever is not understood stays ordinary text.
 */

type Mark = 'strong' | 'em' | 'del';

export type Inline =
  | { type: 'text'; text: string }
  | { type: 'code'; text: string }
  | { type: Mark; children: Inline[] }
  /** Without an address, the link is not allowed. */
  | { type: 'link'; href: string | null; host: string; children: Inline[] };

export type Block =
  | { type: 'heading'; level: number; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'code'; text: string }
  | { type: 'quote'; text: string }
  | { type: 'list'; start: number | null; items: string[] }
  | { type: 'table'; head: string[]; rows: string[][]; right: boolean[] }
  | { type: 'rule' };

const FENCE = /^ {0,3}(`{3,}|~{3,})/;
const HEADING = /^ {0,3}(#{1,6})\s+(.*)$/;
const RULE = /^ {0,3}([-*_])[ \t]*(\1[ \t]*){2,}$/;
const ITEM = /^( *)([-*+]|\d{1,9}[.)])( +|$)/;
const TABLE_LINE = /^[\s|:-]*-[\s|:-]*$/;
/** Characters that change the direction of text, or that nobody sees. They can disguise a link. */
const INVISIBLE = /[\u200B\u200E\u200F\u202A-\u202E\u2060\u2066-\u2069\uFEFF]/g;

/** Divides a text into its blocks. The text inside them is not read yet. */
export function readBlocks(source: string): Block[] {
  const lines = source.replace(INVISIBLE, '').replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const line = (index: number) => lines[index] ?? '';

  function endParagraph() {
    const text = paragraph.join('\n').trim();
    if (text) blocks.push({ type: 'paragraph', text });
    paragraph = [];
  }

  let at = 0;
  while (at < lines.length) {
    const current = line(at);
    const fence = FENCE.exec(current)?.[1];
    const heading = HEADING.exec(current);
    if (fence) {
      endParagraph();
      let end = at + 1;
      while (end < lines.length && !line(end).trim().startsWith(fence)) end += 1;
      blocks.push({ type: 'code', text: lines.slice(at + 1, end).join('\n') });
      at = end + 1;
    } else if (heading) {
      endParagraph();
      const text = (heading[2] ?? '').replace(/\s#+\s*$/, '');
      blocks.push({ type: 'heading', level: heading[1]?.length ?? 1, text });
      at += 1;
    } else if (RULE.test(current)) {
      endParagraph();
      blocks.push({ type: 'rule' });
      at += 1;
    } else if (/^ {0,3}>/.test(current)) {
      endParagraph();
      let end = at;
      while (/^ {0,3}>/.test(line(end))) end += 1;
      const inside = lines.slice(at, end).map((quoted) => quoted.replace(/^ {0,3}> ?/, ''));
      blocks.push({ type: 'quote', text: inside.join('\n') });
      at = end;
    } else if (ITEM.test(current)) {
      endParagraph();
      const [list, end] = readList(lines, at);
      blocks.push(list);
      at = end;
    } else if (current.includes('|') && isTableLine(line(at + 1), current)) {
      endParagraph();
      let end = at + 2;
      while (line(end).includes('|')) end += 1;
      const head = readCells(current);
      const rows = lines.slice(at + 2, end).map((row) => {
        const cells = readCells(row);
        return head.map((_, column) => cells[column] ?? '');
      });
      const right = readCells(line(at + 1)).map((cell) => /-:$/.test(cell));
      blocks.push({ type: 'table', head, rows, right });
      at = end;
    } else {
      if (current.trim()) paragraph.push(current);
      else endParagraph();
      at += 1;
    }
  }
  endParagraph();
  return blocks;
}

/** Reads the items from one line on. What is indented below an item belongs to it. */
function readList(lines: string[], first: number): [Block, number] {
  const [, margin = '', firstMark = ''] = ITEM.exec(lines[first] ?? '') ?? [];
  const isNumbered = /\d/.test(firstMark);
  const items: string[][] = [];
  let indent = 0;
  let at = first;
  for (; at < lines.length; at += 1) {
    const line = lines[at] ?? '';
    const spaces = line.search(/\S/);
    const item = ITEM.exec(line);
    if (spaces < 0) {
      // An empty line ends the list, unless it goes on below.
      const next = lines[at + 1] ?? '';
      const goesOn = next.search(/\S/) >= indent || isItem(next, margin.length, isNumbered);
      if (!goesOn) break;
      items.at(-1)?.push('');
    } else if (item && spaces < margin.length + 2 && spaces < Math.max(indent, 1)) {
      if (/\d/.test(item[2] ?? '') !== isNumbered || RULE.test(line)) break;
      indent = item[0].trimEnd().length + 1;
      items.push([line.slice(item[0].length)]);
    } else if (spaces >= indent || (lines[at - 1] ?? '').trim()) {
      // A line right below an item belongs to it, also without spaces, unless it begins a block.
      if (spaces < indent && (FENCE.test(line) || HEADING.test(line) || /^ *>/.test(line))) break;
      items.at(-1)?.push(line.slice(Math.min(spaces, indent)));
    } else break;
  }
  const start = isNumbered ? parseInt(firstMark, 10) : null;
  return [{ type: 'list', start, items: items.map((item) => item.join('\n').trimEnd()) }, at];
}

function isItem(line: string, margin: number, isNumbered: boolean): boolean {
  const item = ITEM.exec(line);
  return !!item && (item[1]?.length ?? 0) <= margin + 1 && /\d/.test(item[2] ?? '') === isNumbered;
}

const isTableLine = (line: string, head: string): boolean =>
  line.includes('|') && TABLE_LINE.test(line) && readCells(line).length === readCells(head).length;

/** Splits a row at each bar, but not at \| or inside of `code`. */
function readCells(row: string): string[] {
  const cells = [''];
  let inCode = false;
  const text = row.trim().replace(/^\|/, '');
  for (let at = 0; at < text.length; at += 1) {
    const letter = text.charAt(at);
    if (letter === '`') inCode = !inCode;
    if (letter === '\\' && text.charAt(at + 1) === '|') {
      cells[cells.length - 1] += '|';
      at += 1;
    } else if (letter === '|' && !inCode) cells.push('');
    else cells[cells.length - 1] += letter;
  }
  if (cells.length > 1 && !cells.at(-1)?.trim()) cells.pop();
  return cells.map((cell) => cell.trim());
}

const MARKS = [
  ['**', 'strong'],
  ['__', 'strong'],
  ['~~', 'del'],
  ['*', 'em'],
  ['_', 'em'],
] as const;
const DEEPEST = 6;
const isWord = (letter: string) => /[\p{L}\p{N}]/u.test(letter);

/** Reads what is inside a line: bold, code, links and so on. */
export function readInline(source: string, depth = 0, isInLink = false): Inline[] {
  const found: Inline[] = [];
  const find = makeFinder(source);
  let text = '';
  let at = 0;
  const add = (item: Inline, end: number) => {
    if (text) found.push({ type: 'text', text });
    text = '';
    found.push(item);
    at = end;
  };

  while (at < source.length) {
    const letter = source.charAt(at);
    if (letter === '\\' && /[!-/:-@[-`{-~]/.test(source.charAt(at + 1))) {
      text += source.charAt(at + 1);
      at += 2;
      continue;
    }
    if (letter === '`') {
      const ticks = /^`+/.exec(source.slice(at, at + 20))?.[0] ?? '`';
      const end = find(ticks, at + ticks.length);
      if (end > 0) {
        add(
          { type: 'code', text: source.slice(at + ticks.length, end).trim() },
          end + ticks.length,
        );
        continue;
      }
      text += ticks;
      at += ticks.length;
      continue;
    }
    if (!isInLink && (letter === '[' || (letter === '!' && source.charAt(at + 1) === '['))) {
      const begin = at + (letter === '!' ? 2 : 1);
      const middle = find('](', begin);
      const end = middle < 0 ? -1 : endOfAddress(source, middle + 2);
      const label = source.slice(begin, middle);
      if (end > 0 && middle - begin <= 1_000 && !label.includes('\n\n')) {
        const address =
          source
            .slice(middle + 2, end)
            .trim()
            .split(/\s/, 1)[0] ?? '';
        const children =
          letter === '!'
            ? [{ type: 'text' as const, text: `Image: ${label || 'without a name'}` }]
            : readInline(label, depth, true);
        // An image would be loaded without a click, and tell its server that it was seen.
        const link = letter === '!' ? BLOCKED : checkLink(address.replace(/^<|>$/g, ''));
        add({ type: 'link', ...link, children }, end + 1);
        continue;
      }
    }
    if (letter === 'h' && !isInLink && !isWord(source.charAt(at - 1))) {
      const address = /^https?:\/\/[^\s<>"'`*|]+/i.exec(source.slice(at, at + 2_000))?.[0];
      if (address) {
        const clean = address.replace(/[.,;:!?)\]]+$/, '');
        const children: Inline[] = [{ type: 'text', text: clean }];
        add({ type: 'link', ...checkLink(clean), children }, at + clean.length);
        continue;
      }
    }
    if (letter === '<' && /^<br\s*\/?>/i.test(source.slice(at, at + 8))) {
      text += '\n';
      at = source.indexOf('>', at) + 1;
      continue;
    }
    const mark = MARKS.find(([sign]) => source.startsWith(sign, at));
    if (mark && depth < DEEPEST) {
      const [sign, type] = mark;
      const begin = at + sign.length;
      const end = /\s/.test(source.charAt(begin) || ' ') ? -1 : find(sign, begin + 1);
      const isInsideWord =
        letter === '_' &&
        (isWord(source.charAt(at - 1)) || isWord(source.charAt(end + sign.length)));
      if (end > 0 && !isInsideWord && !/\s/.test(source.charAt(end - 1))) {
        const children = readInline(source.slice(begin, end), depth + 1, isInLink);
        add({ type, children }, end + sign.length);
        continue;
      }
      text += sign;
      at = begin;
      continue;
    }
    text += letter;
    at += 1;
  }
  if (text) found.push({ type: 'text', text });
  return found;
}

const LONGEST_ADDRESS = 2_000;

/** Where the address of a link ends. It can have brackets of its own, as on Wikipedia. */
function endOfAddress(source: string, from: number): number {
  let open = 0;
  for (let at = from; at < Math.min(source.length, from + LONGEST_ADDRESS); at += 1) {
    const letter = source.charAt(at);
    if (letter === '\n') return -1;
    if (letter === '(') open += 1;
    if (letter === ')') {
      if (open === 0) return at;
      open -= 1;
    }
  }
  return -1;
}

/** Finds a sign from a place on. It remembers the last one, so a long text is not read twice. */
function makeFinder(source: string) {
  const known = new Map<string, number>();
  return (sign: string, from: number): number => {
    let place = known.get(sign);
    if (place === undefined || (place >= 0 && place < from)) {
      place = source.indexOf(sign, from);
      // In "*a **b** c*", the single star ends after the two double ones.
      while (sign === '*' && source.charAt(place + 1) === '*') {
        const pair = source.indexOf('**', place + 2);
        place = source.indexOf('*', pair < 0 ? place + 2 : pair + 2);
      }
      known.set(sign, place);
    }
    return place;
  };
}

const BLOCKED = { href: null, host: '' };

/**
 * Only web and mail addresses may be opened, and only by a click. The app shows the real host beside
 * the words of the link, because they can say something else.
 */
export function checkLink(address: string): { href: string | null; host: string } {
  let url: URL;
  try {
    url = new URL(address);
  } catch {
    return BLOCKED;
  }
  if (url.protocol === 'mailto:') return { href: url.href, host: url.pathname };
  // "bank.com@evil.com" looks like the bank, but leads to the other one.
  if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return BLOCKED;
  return { href: url.href, host: url.host };
}
