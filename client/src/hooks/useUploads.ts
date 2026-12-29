import { useSyncExternalStore } from 'react';
import type { Result } from '@/api/request';
import { beginUpload, PIECE_BYTES, sendPiece } from '@/api/workApi';
import type { Upload } from '@/types/work';

/** A file that this window sends, or that was refused before it was sent. */
export interface Sending {
  /** The same id as in the backend's list. */
  id: string;
  name: string;
  size: number;
  received: number;
  state: 'sending' | 'paused' | 'lost' | 'refused';
  /** Why it was refused. */
  reason: string;
}

const MOST_AT_ONCE = 2;
const WAITS_MS = [1_000, 2_000, 5_000, 10_000];

/**
 * The files stay here, outside the components, so an upload goes on while the user looks at another
 * screen. After a reload the browser has forgotten the file, but the backend still has the first
 * part. Choosing the same file again then goes on from there.
 */
const files = new Map<string, { file: File; stop: AbortController | null }>();
let list: Sending[] = [];
const listeners = new Set<() => void>();

function change(id: string, values: Partial<Sending>) {
  list = list.map((item) => (item.id === id ? { ...item, ...values } : item));
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The files that this window sends, always up to date. */
export const useSending = () => useSyncExternalStore(subscribe, () => list);

export function addFiles(chosen: Iterable<File>): void {
  for (const file of chosen) {
    const known = list.find(({ id }) => {
      const other = files.get(id)?.file;
      return (
        other?.name === file.name &&
        other.size === file.size &&
        other.lastModified === file.lastModified
      );
    });
    if (known) {
      if (known.state !== 'refused') resumeUpload(known.id);
      continue;
    }
    const id = crypto.randomUUID();
    files.set(id, { file, stop: null });
    const { name, size } = file;
    list = [{ id, name, size, received: 0, state: 'sending', reason: '' }, ...list];
  }
  change('', {});
  startNext();
}

export function pauseUpload(id: string): void {
  files.get(id)?.stop?.abort();
  change(id, { state: 'paused' });
  startNext();
}

export function resumeUpload(id: string): void {
  change(id, { state: 'sending' });
  startNext();
}

/** Forgets a file here. The backend is told separately. */
export function forgetUpload(id: string): void {
  files.get(id)?.stop?.abort();
  files.delete(id);
  list = list.filter((item) => item.id !== id);
  change('', {});
  startNext();
}

/** Sends the oldest files first, and only a few at once, so that other calls find a free line. */
function startNext() {
  let places = MOST_AT_ONCE - [...files.values()].filter(({ stop }) => stop).length;
  for (const { id, state } of [...list].reverse()) {
    const entry = files.get(id);
    if (places <= 0 || !entry || entry.stop || state === 'paused' || state === 'refused') continue;
    places -= 1;
    const stop = new AbortController();
    entry.stop = stop;
    void send(id, entry.file, stop.signal).finally(() => {
      // Pausing and resuming quickly can have started it again already.
      if (entry.stop === stop) entry.stop = null;
      startNext();
    });
  }
}

/** Sends a file piece by piece, and tries again for as long as the connection is lost. */
async function send(firstId: string, file: File, signal: AbortSignal): Promise<void> {
  let id = firstId;
  let received: number | null = null; // Not known, so the backend must be asked.
  for (let failures = 0; !signal.aborted;) {
    const result: Result<Upload> =
      received === null
        ? await beginUpload(id, file, signal)
        : await sendPiece(id, received, file.slice(received, received + PIECE_BYTES), signal);
    if (signal.aborted) return;
    if ('data' in result) {
      const upload: Upload = result.data;
      if (upload.id !== id) {
        // The backend knows this file from before, under its first name.
        const entry = files.get(id);
        if (entry) files.set(upload.id, entry);
        files.delete(id);
        change(id, { id: upload.id });
        id = upload.id;
      }
      if (upload.status !== 'uploading') {
        forgetUpload(id); // From here on, the backend's own list shows it.
        return;
      }
      failures = 0;
      received = upload.received;
      change(id, { received: upload.received, state: 'sending' });
      continue;
    }
    const { kind, message } = result.failure;
    received = null;
    if (kind === 'refused') {
      change(id, { state: 'refused', reason: message });
      files.delete(id);
      return;
    }
    if (kind === 'changed_elsewhere' && failures === 0) {
      failures = 1; // The backend has more or less than we thought. Ask, and go on.
      continue;
    }
    change(id, { state: 'lost' });
    const wait = WAITS_MS[Math.min(failures, WAITS_MS.length - 1)];
    failures += 1;
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
}
