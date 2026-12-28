import { useEffect, useState, useSyncExternalStore } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { ConflictDialog } from '@/components/organisms/ConflictDialog/ConflictDialog';
import type { Note } from '@/types/api';
import { closeAutosave, openAutosave, type AutosaveState, type NoteSave } from '@/utils/autosave';
import { formatDue } from '@/utils/dates';
import { TRIES, type SaveResult } from '@/utils/saveWithRetry';
import styles from './NoteEditor.module.scss';

interface NoteEditorProps {
  note: Note;
  /** False while the backend cannot be reached. */
  canSave: boolean;
  onSave: (save: NoteSave) => Promise<SaveResult<Note>>;
  /** Called when the user leaves and the last text could not be saved. */
  onUnsaved: () => void;
  onPin: () => void;
  onHistory: () => void;
  onDelete: () => void;
}

/** Writes a note. There is no Save button: the text is saved a moment after the user stops typing. */
export function NoteEditor(props: NoteEditorProps) {
  const { note, canSave, onSave, onUnsaved, onPin, onHistory, onDelete } = props;
  const [autosave] = useState(() => openAutosave(note, onSave));
  const state = useSyncExternalStore(autosave.subscribe, autosave.getState);
  const { values, base, phase, failure } = state;
  const [isDeciding, setIsDeciding] = useState(true);
  const isUnsaved = phase !== 'saved';

  useEffect(() => autosave.refresh(note), [autosave, note]);

  useEffect(() => {
    if (canSave) autosave.retry(); // The backend is back.
  }, [autosave, canSave]);

  useEffect(
    () => () => {
      void closeAutosave(note.id).then((isSaved) => {
        if (!isSaved) onUnsaved();
      });
    },
    // Only when the user leaves the note.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [note.id],
  );

  useEffect(() => {
    if (!isUnsaved) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    addEventListener('beforeunload', ask);
    return () => removeEventListener('beforeunload', ask);
  }, [isUnsaved]);

  const [tone, label] = describe(state);
  return (
    <div className={styles.editor}>
      <div className={styles.bar}>
        <Pill tone={tone} dot>
          {label}
        </Pill>
        <span />
        <Button variant="secondary" aria-pressed={note.pinned} disabled={!canSave} onClick={onPin}>
          {note.pinned ? 'Unpin' : 'Pin'}
        </Button>
        <Button variant="secondary" icon="history" onClick={onHistory}>
          History
        </Button>
        <Button
          variant="ghost"
          icon="trash-2"
          aria-label="Delete note"
          disabled={!canSave}
          onClick={onDelete}
        />
      </div>
      {/* Only problems are read aloud. Hearing "Saved" after every pause would disturb the writer. */}
      <div role="status">
        {phase === 'saving' && state.attempt > 1 && (
          <span className="visually-hidden">Saving did not work. Trying again.</span>
        )}
        {phase === 'failed' && failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.title} {failure.message} Your text is kept here.
          </Notice>
        )}
        {phase === 'conflict' && !isDeciding && (
          <Notice tone="warning" icon="refresh-cw" title="Not saved.">
            This note changed somewhere else, and you have not chosen yet.
          </Notice>
        )}
      </div>
      {phase === 'failed' && (
        <Button variant="secondary" icon="refresh-cw" onClick={() => autosave.retry()}>
          Try again
        </Button>
      )}
      {phase === 'conflict' && !isDeciding && (
        <Button variant="secondary" onClick={() => setIsDeciding(true)}>
          Choose what to keep
        </Button>
      )}
      <FormField
        label="Title"
        placeholder="Untitled note"
        maxLength={200}
        autoComplete="off"
        value={values.title}
        onChange={(event) => autosave.change({ title: event.target.value })}
      />
      <FormField
        label="Tags"
        placeholder="Separate tags with commas"
        autoComplete="off"
        value={values.tags}
        onChange={(event) => autosave.change({ tags: event.target.value })}
      />
      <textarea
        aria-label="Text"
        className={styles.text}
        value={values.text}
        onChange={(event) => autosave.change({ text: event.target.value })}
      />
      <p className={styles.version}>
        Edited {formatDue({ at: base.updated_at, zone: '' })} · version {base.version}
      </p>
      {phase === 'conflict' && isDeciding && failure?.conflict && (
        <ConflictDialog
          conflict={failure.conflict}
          onChoose={(choice) => autosave.resolve(choice)}
          onClose={() => setIsDeciding(false)}
        />
      )}
    </div>
  );
}

function describe({ phase, attempt }: AutosaveState): [Tone, string] {
  switch (phase) {
    case 'saved':
      return ['success', 'Saved'];
    case 'waiting':
      return ['neutral', 'Not saved yet'];
    case 'saving':
      return attempt > 1 ? ['warning', `Retrying ${attempt} of ${TRIES}`] : ['neutral', 'Saving…'];
    default:
      return ['error', 'Not saved'];
  }
}
