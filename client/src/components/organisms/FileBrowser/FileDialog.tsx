import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { TextFile } from '@/types/api';
import type { Failure } from '@/types/failure';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { fileName, plainLines } from '@/utils/files';
import type { SaveResult } from '@/utils/saveWithRetry';
import styles from './FileBrowser.module.scss';

interface FileDialogProps {
  path: string;
  /** Undefined until it is loaded. */
  file: TextFile | undefined;
  /** Why the file cannot be shown. */
  failure: Failure | null;
  /** False while the backend cannot be reached. */
  canSave: boolean;
  /** Without a version, a new file is made. */
  onSave: (text: string, version: string | null) => Promise<Failure | null>;
  /** Reads the file again, as it is now. */
  onRead: () => Promise<SaveResult<TextFile>>;
  onClose: () => void;
}

/** Shows a text file. It can be changed if the user allows that for its folder. */
export function FileDialog({ path, file, failure, ...actions }: FileDialogProps) {
  return (
    <Dialog title={fileName(path)} size="wide" onClose={actions.onClose}>
      {file ? (
        <TextEditor file={file} {...actions} />
      ) : failure ? (
        <Notice tone="warning" icon="info" title="This file cannot be shown.">
          {failure.message}
        </Notice>
      ) : (
        <p role="status">Opening…</p>
      )}
    </Dialog>
  );
}

/** What the user typed and has not saved, and the version of the file that they started from. */
interface Draft {
  text: string;
  version: string;
}

type TextEditorProps = Omit<FileDialogProps, 'path' | 'failure'> & { file: TextFile };

function TextEditor({ file, canSave, onSave, onRead, onClose }: TextEditorProps) {
  const name = `file.${file.path}`;
  const canWrite = file.can_write;
  const [restored] = useState(() => (canWrite ? loadDraft<Draft>(name) : null));
  const [saved, setSaved] = useState(() => plainLines(file.text));
  const [draft, setDraft] = useState<Draft>(restored ?? { text: saved, version: file.version });
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const isDirty = draft.text !== saved;
  const isConflict = failure?.kind === 'changed_elsewhere';

  useEffect(() => box.current?.focus(), []); // The window opened before the text was there.

  function change(text: string) {
    const next = { ...draft, text };
    setDraft(next);
    if (text === saved) clearDraft(name);
    else saveDraft(name, next); // Survives closing, a reload or a new sign-in.
  }

  async function run(work: () => Promise<Failure | null>) {
    setIsBusy(true);
    setFailure(await work());
    setIsBusy(false);
  }

  async function save(version: string | null) {
    const problem = await onSave(draft.text, version);
    if (!problem) {
      clearDraft(name);
      onClose();
    }
    return problem;
  }

  async function keepMine() {
    const now = await onRead();
    return save('data' in now ? now.data.version : null); // It may be gone. Then it is made again.
  }

  async function takeTheirs() {
    const now = await onRead();
    if ('failure' in now) return now.failure;
    const text = plainLines(now.data.text);
    clearDraft(name);
    setSaved(text);
    setDraft({ text, version: now.data.version });
    box.current?.focus(); // The button that had the focus is gone.
    return null;
  }

  return (
    <div className={styles.editor}>
      <p className={styles.where}>
        {file.path}
        {!canWrite && ' · Read only. You can change this in the list of folders.'}
      </p>
      {restored && isDirty && !failure && (
        <p role="status">Your unsaved changes are back. Choose Cancel to discard them.</p>
      )}
      {failure && (
        <Notice tone={isConflict ? 'warning' : 'error'} icon="circle-alert" title="Not saved.">
          {isConflict ? '' : failure.title} {failure.message} Your text is still here.
        </Notice>
      )}
      {isConflict && (
        <div className={styles.actions}>
          <Button variant="secondary" loading={isBusy} onClick={() => void run(takeTheirs)}>
            Take the other version
          </Button>
          <Button variant="secondary" loading={isBusy} onClick={() => void run(keepMine)}>
            Save mine instead
          </Button>
        </div>
      )}
      <textarea
        ref={box}
        aria-label={`Text of ${fileName(file.path)}`}
        spellCheck={false}
        readOnly={!canWrite || isBusy}
        value={draft.text}
        onChange={(event) => change(event.target.value)}
      />
      <div className={styles.actions}>
        <Button
          variant="secondary"
          onClick={() => {
            clearDraft(name);
            onClose();
          }}
        >
          {isDirty ? 'Cancel' : 'Close'}
        </Button>
        {canWrite && !isConflict && (
          <Button
            loading={isBusy}
            disabled={!canSave || !isDirty}
            onClick={() => void run(() => save(draft.version))}
          >
            Save
          </Button>
        )}
      </div>
    </div>
  );
}
