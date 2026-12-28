import { useRef, useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import { Button } from '@/components/atoms/Button/Button';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import type { AllowedFolder } from '@/types/api';
import type { Failure } from '@/types/failure';
import { showDay, wallClock } from '@/utils/dates';
import styles from './AllowedFolders.module.scss';

interface AllowedFoldersProps {
  folders: AllowedFolder[];
  /** The allowed folder that is open in the browser. */
  openPath: string | undefined;
  /** False while the backend cannot be reached. */
  canSave: boolean;
  linkTo: (path: string) => string;
  onAdd: () => void;
  onChange: (folder: AllowedFolder) => void;
  /** Returns whether the folder is off the list. */
  onRemove: (folder: AllowedFolder) => Promise<boolean>;
}

const showDate = (time: string) =>
  showDay(wallClock(Date.parse(time)).slice(0, 10), { dateStyle: 'medium' });

/** The folders that Lumi may use, and what it may do there. */
export function AllowedFolders(props: AllowedFoldersProps) {
  const { folders, openPath, canSave, linkTo, onAdd, onChange, onRemove } = props;
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <section className={styles.card} aria-labelledby="folders">
      <header>
        <h2 id="folders" ref={heading} tabIndex={-1}>
          Folders Lumi may use
        </h2>
        <Button variant="secondary" icon="plus" disabled={!canSave} onClick={onAdd}>
          Add folder
        </Button>
      </header>
      {folders.length > 0 && (
        <ul>
          {folders.map((folder) => (
            <li key={folder.id}>
              <div>
                <Link
                  to={linkTo(folder.path)}
                  className={styles.path}
                  aria-current={folder.path === openPath || undefined}
                >
                  {folder.path}
                </Link>
                <p className={styles.small}>
                  {folder.can_write ? 'Read and write' : 'Read only'} · added{' '}
                  {showDate(folder.added_at)}
                  {!folder.is_there && <span className={styles.missing}> · Not found now</span>}
                </p>
              </div>
              <Button
                variant="ghost"
                icon="pencil"
                aria-label={`Change what Lumi may do in ${folder.path}`}
                disabled={!canSave}
                onClick={() => onChange(folder)}
              />
              <Button
                variant="ghost"
                icon="trash-2"
                aria-label={`Remove ${folder.path} from the list`}
                disabled={!canSave}
                onClick={() => {
                  // The row with the button is gone, and the focus must not get lost with it.
                  void onRemove(folder).then((isGone) => isGone && heading.current?.focus());
                }}
              />
            </li>
          ))}
        </ul>
      )}
      <p className={styles.small}>
        Anything outside these folders is out of reach, for chat, assistants, workflows and the
        knowledge base. Removing a folder here does not delete its files.
      </p>
    </section>
  );
}

interface FolderDialogProps {
  /** Empty for a new folder. */
  path: string;
  /** A folder that is on the list already. Only what Lumi may do there can change. */
  folder: AllowedFolder | null;
  canSave: boolean;
  onSave: (path: string, canWrite: boolean) => Promise<Failure | null>;
  onClose: () => void;
}

const ACCESS = { read: 'Read only', write: 'Read and write' };

export function FolderDialog({ path, folder, canSave, onSave, onClose }: FolderDialogProps) {
  const [typed, setTyped] = useState(path);
  const [access, setAccess] = useState<keyof typeof ACCESS>(folder?.can_write ? 'write' : 'read');
  const [error, setError] = useState<string>();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function save(event: SyntheticEvent) {
    event.preventDefault();
    if (isSaving) return;
    setFailure(null);
    if (!typed.trim()) {
      setError('Enter the path of a folder.');
      return;
    }
    setIsSaving(true);
    const problem = await onSave(typed, access === 'write');
    setIsSaving(false);
    const reason = problem?.fields[0]?.message;
    setError(reason);
    if (problem && !reason) setFailure(problem);
  }

  return (
    <Dialog title={folder ? 'Change this folder' : 'Add a folder'} onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void save(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.title} {failure.message}
          </Notice>
        )}
        <FormField
          label="Path of the folder"
          isPath
          required
          readOnly={folder !== null}
          autoComplete="off"
          spellCheck={false}
          maxLength={4000}
          placeholder="D:\Work\Alpha"
          data-autofocus={folder ? undefined : true}
          value={typed}
          error={error}
          help={
            folder
              ? undefined
              : 'In File Explorer, right-click the folder, choose “Copy as path” and paste it here.'
          }
          onChange={(event) => {
            setTyped(event.target.value);
            setError(undefined);
          }}
        />
        <SegmentedControl
          label="What Lumi may do there"
          options={['read', 'write'] as const}
          describe={(option) => ACCESS[option]}
          value={access}
          onChange={setAccess}
        />
        <p className={styles.small}>
          {access === 'read'
            ? 'Lumi can look at everything in this folder, but never change it.'
            : 'Lumi can also change text files in this folder and add new ones. It cannot delete files.'}
        </p>
        <div className={styles.actions}>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={isSaving} disabled={!canSave}>
            {folder ? 'Save' : 'Allow folder'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
