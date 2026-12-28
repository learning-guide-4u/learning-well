import type { Conflict, Note, NoteChanges } from '@/types/api';
import type { Failure } from '@/types/failure';
import { clearDraft, loadDraft, saveDraft } from './draft';
import type { SaveResult } from './saveWithRetry';

const WAIT_MS = 1_000;

/** What the user types. The tags are one text, with commas between them. */
export interface NoteValues {
  title: string;
  tags: string;
  text: string;
}

export interface NoteSave {
  id: string;
  baseVersion: number;
  saveId: string;
  changes: NoteChanges;
  onRetry: (attempt: number) => void;
}

export interface AutosaveState {
  values: NoteValues;
  /** The version that the typed text is based on. */
  base: Note;
  phase: 'saved' | 'waiting' | 'saving' | 'failed' | 'conflict';
  /** Above 1 while a save is sent again. */
  attempt: number;
  failure: Failure | null;
}

export const toNoteValues = ({ title, tags, text }: Note): NoteValues => ({
  title,
  tags: tags.join(', '),
  text,
});

const readTags = (text: string) => [
  ...new Set(
    text
      .split(',')
      .map((tag) => tag.trim())
      .filter(Boolean),
  ),
];

/** The fields that differ from the saved note. */
export function toNoteChanges({ title, tags, text }: NoteValues, base: Note): NoteChanges {
  const changes: NoteChanges = {};
  if (title !== base.title) changes.title = title;
  if (text !== base.text) changes.text = text;
  const list = readTags(tags);
  if (JSON.stringify(list) !== JSON.stringify(base.tags)) changes.tags = list;
  return changes;
}

/**
 * Saves a note a moment after the user stops typing. It is not part of a component, so a save goes
 * on when the user opens another note. Saves of one note never overlap.
 */
export class Autosave {
  private state: AutosaveState;
  private readonly listeners = new Set<() => void>();
  private readonly send: (save: NoteSave) => Promise<SaveResult<Note>>;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private work: Promise<void> | null = null;

  constructor(note: Note, send: (save: NoteSave) => Promise<SaveResult<Note>>) {
    this.send = send;
    const draft = loadDraft<Pick<AutosaveState, 'values' | 'base'>>(`note.${note.id}`);
    const { values, base } = draft ?? { values: toNoteValues(note), base: note };
    this.state = { values, base, phase: 'saved', attempt: 1, failure: null };
    if (draft) this.schedule();
  }

  getState = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  get isWatched() {
    return this.listeners.size > 0;
  }

  change(typed: Partial<NoteValues>) {
    this.set({ values: { ...this.state.values, ...typed } });
    this.keepDraft();
    // During a save or a conflict, the new text waits for its end.
    if (this.state.phase !== 'saving' && this.state.phase !== 'conflict') this.schedule();
  }

  /** Shows a newer version from the backend, unless the user has unsaved text. */
  refresh(note: Note) {
    if (this.state.phase === 'saved' && note.version > this.state.base.version) {
      this.set({ values: toNoteValues(note), base: note });
    }
  }

  /** Saves at once what is not saved yet. Returns false if that did not work. */
  async flush(): Promise<boolean> {
    for (;;) {
      if (this.work) await this.work;
      else if (this.state.phase === 'waiting') await this.save();
      else return this.state.phase === 'saved';
    }
  }

  retry() {
    if (this.state.phase === 'failed') void this.save();
  }

  /** Ends a conflict. The chosen text becomes a change to the version that was saved elsewhere. */
  resolve(choice: 'mine' | 'theirs' | 'combined') {
    const conflict = this.state.failure?.conflict;
    if (!conflict) return;
    const { theirs, combined } = conflict as Conflict & { theirs: Note; combined: Note | null };
    const values = toNoteValues(choice === 'combined' && combined ? combined : theirs);
    if (choice === 'mine') {
      // Only what the user changed. The other fields keep what was saved elsewhere.
      const mine = this.state.values;
      const changed = toNoteChanges(mine, this.state.base);
      if (changed.title !== undefined) values.title = mine.title;
      if (changed.text !== undefined) values.text = mine.text;
      if (changed.tags !== undefined) values.tags = mine.tags;
    }
    this.set({ values, base: theirs, phase: 'saved', failure: null });
    this.keepDraft();
    this.schedule();
    void this.flush();
  }

  private save(): Promise<void> {
    clearTimeout(this.timer);
    this.work ??= this.saveOnce().finally(() => {
      this.work = null;
    });
    return this.work;
  }

  private async saveOnce() {
    const { values: sent, base } = this.state;
    const changes = toNoteChanges(sent, base);
    this.set({ phase: 'saving', attempt: 1, failure: null });
    const result = await this.send({
      id: base.id,
      baseVersion: base.version,
      saveId: crypto.randomUUID(),
      changes,
      onRetry: (attempt) => this.set({ attempt }),
    });
    if ('failure' in result) {
      const { failure } = result;
      this.set({ phase: failure.conflict ? 'conflict' : 'failed', failure });
      return;
    }
    // Fields that only someone else changed are now in the saved note. Show them too.
    const now = { ...this.state.values };
    const saved = toNoteValues(result.data);
    for (const name of ['title', 'tags', 'text'] as const) {
      if (changes[name] === undefined && now[name] === sent[name]) now[name] = saved[name];
    }
    this.set({ values: now, base: result.data, phase: 'saved' });
    this.keepDraft();
    this.schedule(); // The user may have typed more in the meantime.
  }

  private schedule() {
    clearTimeout(this.timer);
    const isDirty = this.isDirty();
    this.set({ phase: isDirty ? 'waiting' : 'saved', failure: null });
    if (isDirty) this.timer = setTimeout(() => void this.save(), WAIT_MS);
  }

  private isDirty() {
    return Object.keys(toNoteChanges(this.state.values, this.state.base)).length > 0;
  }

  private keepDraft() {
    const { values, base } = this.state;
    if (this.isDirty()) saveDraft(`note.${base.id}`, { values, base });
    else clearDraft(`note.${base.id}`);
  }

  private set(changes: Partial<AutosaveState>) {
    this.state = { ...this.state, ...changes };
    for (const listener of this.listeners) listener();
  }
}

const active = new Map<string, Autosave>();

/** Returns the autosave of a note. One that is still busy is used again, so saves never compete. */
export function openAutosave(note: Note, send: (save: NoteSave) => Promise<SaveResult<Note>>) {
  const autosave = active.get(note.id) ?? new Autosave(note, send);
  active.set(note.id, autosave);
  return autosave;
}

/** Call this when the user leaves the note. Returns false if some text could not be saved. */
export async function closeAutosave(id: string): Promise<boolean> {
  const autosave = active.get(id);
  if (!autosave) return true;
  const isSaved = await autosave.flush();
  if (!autosave.isWatched) active.delete(id); // Unsaved text is in the draft.
  return isSaved;
}
