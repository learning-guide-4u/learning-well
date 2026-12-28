import { diffLines } from 'diff';
import type { Note } from '@/types/api';

const LIMIT_MS = 1_000;

/** One line of the comparison. A missing side is null. */
export interface ComparedLine {
  old: string | null;
  new: string | null;
  isSame: boolean;
}

/** The title and the tags are compared too, as the first lines. */
const toText = ({ title, tags, text }: Note) =>
  [`Title: ${title}`, ...(tags.length > 0 ? [`Tags: ${tags.join(', ')}`] : []), '', text].join(
    '\n',
  );

const toLines = (text: string) => text.replace(/\n$/, '').split('\n');

export function compareNotes(before: Note, after: Note) {
  const [oldText, newText] = [`${toText(before)}\n`, `${toText(after)}\n`];
  // Two very long and very different texts take too long. They are then shown as fully replaced.
  const parts = diffLines(oldText, newText, { timeout: LIMIT_MS }) ?? [
    { value: oldText, removed: true, added: false },
    { value: newText, removed: false, added: true },
  ];
  const lines: ComparedLine[] = [];
  let [added, removed] = [0, 0];
  let waiting: string[] = []; // Removed lines, which stand beside the lines that replace them.
  const flush = (replacements: string[]) => {
    for (let n = 0; n < Math.max(waiting.length, replacements.length); n += 1) {
      lines.push({ old: waiting[n] ?? null, new: replacements[n] ?? null, isSame: false });
    }
    waiting = [];
  };
  for (const part of parts) {
    const found = toLines(part.value);
    if (part.removed) {
      removed += found.length;
      waiting = found;
    } else if (part.added) {
      added += found.length;
      flush(found);
    } else {
      flush([]);
      lines.push(...found.map((line) => ({ old: line, new: line, isSame: true })));
    }
  }
  flush([]);
  return { lines, added, removed };
}
