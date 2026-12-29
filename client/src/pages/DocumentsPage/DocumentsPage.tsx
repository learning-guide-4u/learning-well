import { useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import {
  useForgetFolderMutation,
  useGetDocumentsQuery,
  useIndexFolderMutation,
  useReadAgainMutation,
} from '@/api/documentsApi';
import { useGetFoldersQuery } from '@/api/lumiApi';
import errorImage from '@/assets/illustrations/ill-error.svg';
import noFolder from '@/assets/illustrations/ill-no-folder.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { FileProblem, IndexedFolder, IndexRun } from '@/types/documents';
import type { Failure } from '@/types/failure';
import { fileName, linkToFile } from '@/utils/files';
import { showCount } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { percentOf, whenOf } from '@/utils/work';
import styles from './DocumentsPage.module.scss';

const WATCH_MS = 1_500;
const FIRST_PROBLEMS = 5;

const STATES: Record<IndexedFolder['state'], [Tone, string]> = {
  ready: ['success', 'Up to date'],
  indexing: ['neutral', 'Indexing'],
  damaged: ['error', 'Needs repair'],
  missing: ['warning', 'Folder not found'],
  stopped: ['warning', 'Not finished'],
};
const HINTS: Partial<Record<IndexedFolder['state'], string>> = {
  damaged: 'A part of the index is damaged. “Repair index” reads only the damaged files again.',
  missing: 'It was moved, or its drive is not connected. What Lumi knows from it is kept.',
  stopped: 'The last run did not finish. “Re-index” goes on where it stopped.',
};
const files = (count: number) => `${showCount(count)} ${count === 1 ? 'file' : 'files'}`;

/** The folders that Lumi has read, so that it can search and quote what is in them. */
export default function DocumentsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [isWatching, setIsWatching] = useState(false);
  const { data, error, isLoading, refetch } = useGetDocumentsQuery(undefined, {
    refetchOnMountOrArgChange: true,
    pollingInterval: isWatching ? WATCH_MS : 0,
  });
  const showSkeleton = useSkeleton(isLoading);
  const [isAdding, setIsAdding] = useState(false);
  const [indexFolder] = useIndexFolderMutation();
  const [readAgain] = useReadAgainMutation();
  const [forgetFolder] = useForgetFolderMutation();
  const toast = useToast();

  const isBusy = data?.folders.some(({ state }) => state === 'indexing') ?? false;
  if (isBusy !== isWatching) setIsWatching(isBusy);

  if (showSkeleton) return <ListSkeleton label="Loading your documents…" />;
  if (!data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load your documents"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  async function add(path: string): Promise<Failure | null> {
    const result = await saveWithRetry(() => indexFolder(path));
    if ('failure' in result) return result.failure;
    toast({ text: `Lumi reads “${fileName(path)}” now. You can go on working.` });
    return null;
  }

  async function read(folder: IndexedFolder, repair: boolean) {
    const result = await saveWithRetry(() => readAgain({ id: folder.id, repair }));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not started. ${result.failure.title}` });
    }
  }

  async function forget(folder: IndexedFolder) {
    const name = fileName(folder.path);
    const result = await saveWithRetry(() => forgetFolder(folder.id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not removed. ${result.failure.title}` });
      return;
    }
    toast({
      text: `Lumi forgot what is in “${name}”. Your files are untouched.`,
      action: { label: 'Undo', onClick: () => void add(folder.path) },
    });
  }

  const { folders, problems, has_meaning: hasMeaning } = data;
  const last = folders
    .filter(({ run }) => run)
    .toSorted((a, b) => (b.run?.started_at ?? '').localeCompare(a.run?.started_at ?? ''))[0];

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>
          Your folders turned into something Lumi can search and quote.{' '}
          {folders.length > 0 && <Link to="/ask">Ask your documents</Link>}
        </p>
        <Button icon="plus" disabled={isOffline} onClick={() => setIsAdding(true)}>
          Add folder to index
        </Button>
      </div>
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This page may be out of date. Lumi tries again.</ListNotice>
      )}
      {!hasMeaning && (
        <ListNotice icon="info">
          Lumi finds documents only by their words for now. To find them by meaning too, run{' '}
          <code>python -m app get-model</code> once in the server folder, and then re-index.
        </ListNotice>
      )}
      {folders.length === 0 ? (
        <ListState image={noFolder} title="No folder is indexed yet">
          Choose “Add folder to index”. Lumi reads the text, Markdown, Word, Excel, CSV and PDF
          files in it. Everything stays on this computer.
        </ListState>
      ) : (
        <div className={styles.columns}>
          <section className={styles.card} aria-labelledby="indexed">
            <h2 id="indexed">Indexed folders</h2>
            <ul className={styles.folders}>
              {folders.map((folder) => (
                <Folder
                  key={folder.id}
                  folder={folder}
                  canAct={!isOffline}
                  hasMeaning={hasMeaning}
                  onRead={(repair) => read(folder, repair)}
                  onForget={() => forget(folder)}
                />
              ))}
            </ul>
          </section>
          <div className={styles.side}>
            {last?.run && <LastRun folder={last} run={last.run} />}
            {problems.length > 0 && <Problems problems={problems} />}
          </div>
        </div>
      )}
      {isAdding && <AddDialog onAdd={add} onClose={() => setIsAdding(false)} />}
    </div>
  );
}

interface FolderProps {
  folder: IndexedFolder;
  canAct: boolean;
  hasMeaning: boolean;
  onRead: (repair: boolean) => Promise<void>;
  onForget: () => Promise<void>;
}

function Folder({ folder, canAct, hasMeaning, onRead, onForget }: FolderProps) {
  const { path, state, run, files: count, passages, without_meaning: without } = folder;
  const [busy, setBusy] = useState<'read' | 'repair' | 'forget' | null>(null);
  const [tone, name] = STATES[state];
  const isIndexing = state === 'indexing';
  // A run that is finished is the last one. The next has not begun yet.
  const current = isIndexing && run && !run.finished_at ? run : null;

  async function act(what: 'read' | 'repair' | 'forget', work: () => Promise<void>) {
    setBusy(what);
    await work();
    setBusy(null);
  }

  return (
    <li>
      <div className={styles.name}>
        <strong>{path}</strong>
        <Pill tone={tone} dot>
          {name}
        </Pill>
      </div>
      <p>
        {files(count)} · {showCount(passages)} passages
        {!isIndexing && run?.finished_at && ` · looked at ${whenOf(run.finished_at)}`}
      </p>
      {current ? (
        <p className={styles.progress}>
          <progress
            aria-label={`Progress of ${path}`}
            max={current.total || 1}
            value={current.done}
          />
          {current.total > 0
            ? `${percentOf(current.done, current.total)}% · ${showCount(current.done)} of ${files(current.total)}`
            : 'Looking for files…'}
        </p>
      ) : (
        isIndexing && (
          <p>
            Waiting to start. <Link to="/jobs">See all jobs</Link>
          </p>
        )
      )}
      {run && run.resumed_from > 0 && (
        <p>
          ↻ Indexing was interrupted. It went on from file {showCount(run.resumed_from)} of{' '}
          {showCount(run.total)}. Nothing was lost or indexed twice.
        </p>
      )}
      {HINTS[state] && <p>{HINTS[state]}</p>}
      {hasMeaning && without > 0 && !isIndexing && (
        <p>{showCount(without)} passages are found only by their words until you re-index.</p>
      )}
      <div className={styles.actions}>
        <Button
          variant="secondary"
          icon="refresh-cw"
          aria-label={`Re-index ${path}`}
          loading={busy === 'read'}
          disabled={!canAct || isIndexing}
          onClick={() => void act('read', () => onRead(false))}
        >
          Re-index
        </Button>
        <Button
          variant="secondary"
          icon="wrench"
          aria-label={`Repair index of ${path}`}
          loading={busy === 'repair'}
          disabled={!canAct || isIndexing}
          onClick={() => void act('repair', () => onRead(true))}
        >
          Repair index
        </Button>
        <Button
          variant="ghost"
          icon="trash-2"
          aria-label={`Take ${path} out of the index`}
          loading={busy === 'forget'}
          disabled={!canAct}
          onClick={() => void act('forget', onForget)}
        />
      </div>
    </li>
  );
}

function LastRun({ folder, run }: { folder: IndexedFolder; run: IndexRun }) {
  // Files that could not be read before and have not changed are not tried again.
  const stillFailed = Math.max(0, folder.failed - run.failed);
  const rows = [
    ['Looked at', run.done, true],
    ['Changed (re-indexed)', run.changed, true],
    ['Unchanged (skipped)', Math.max(0, run.unchanged - stillFailed), true],
    ['Moved or renamed', run.moved, false],
    ['Deleted', run.removed, false],
    ['Could not read', run.failed + stillFailed, true],
    ['Other kinds of files', run.other, false],
  ] as const;
  return (
    <section className={styles.card}>
      <h2>{run.is_repair ? 'Last repair' : 'Last run'}</h2>
      <p>
        {fileName(folder.path)} · {whenOf(run.started_at)}
      </p>
      <dl className={styles.numbers}>
        {rows.map(
          ([label, value, isAlways]) =>
            (isAlways || value > 0) && (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{showCount(value)}</dd>
              </div>
            ),
        )}
      </dl>
    </section>
  );
}

function Problems({ problems }: { problems: FileProblem[] }) {
  const [isOpen, setIsOpen] = useState(false);
  const shown = isOpen ? problems : problems.slice(0, FIRST_PROBLEMS);
  const failed = problems.filter(({ is_partly: isPartly }) => !isPartly).length;
  const partly = problems.length - failed;
  return (
    <section className={styles.card}>
      <h2>
        Could not read ({showCount(failed)})
        {partly > 0 && `, read with gaps (${showCount(partly)})`}
      </h2>
      <ul className={styles.problems}>
        {shown.map(({ path, name, problem, is_partly: isPartly }) => (
          <li key={path}>
            <Link to={linkToFile(path)} title={path}>
              {name}
            </Link>
            <span>
              {isPartly && 'Read, but: '}
              {problem}
            </span>
          </li>
        ))}
      </ul>
      {problems.length > FIRST_PROBLEMS && (
        <Button variant="ghost" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)}>
          {isOpen ? 'Show fewer' : `Show all ${showCount(problems.length)}`}
        </Button>
      )}
    </section>
  );
}

interface AddDialogProps {
  onAdd: (path: string) => Promise<Failure | null>;
  onClose: () => void;
}

/** Only allowed folders can be chosen, or a folder inside one. */
function AddDialog({ onAdd, onClose }: AddDialogProps) {
  const { data, error } = useGetFoldersQuery();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const allowed = data?.filter((folder) => folder.is_there) ?? [];

  async function add(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    const values = new FormData(event.currentTarget);
    const root = String(values.get('root'));
    const inside = String(values.get('inside')).replace(/^[\s\\/]+|[\s\\/]+$/g, '');
    const separator = root.includes('\\') ? '\\' : '/';
    setIsSaving(true);
    const problem = await onAdd(inside ? root.replace(/[\\/]$/, '') + separator + inside : root);
    setIsSaving(false);
    setFailure(problem);
    if (!problem) onClose();
  }

  return (
    <Dialog title="Add a folder to the index" onClose={onClose}>
      {data && allowed.length === 0 ? (
        <div className={styles.form}>
          <p>
            Lumi may not use any folder yet. Allow one on the <Link to="/files">Files</Link> screen
            first, and then come back.
          </p>
        </div>
      ) : (
        <form className={styles.form} onSubmit={(event) => void add(event)}>
          {(failure ?? error) && (
            <Notice tone="error" icon="circle-alert" title="Not added.">
              {(failure ?? toFailure(error)).title} {(failure ?? toFailure(error)).message}
            </Notice>
          )}
          <FormField
            label="Allowed folder"
            help="Only folders that you allowed on the Files screen."
          >
            {(control) => (
              <Select
                {...control}
                name="root"
                data-autofocus
                options={allowed.map(({ path }) => path)}
              />
            )}
          </FormField>
          <FormField
            label="Only a folder inside it (optional)"
            name="inside"
            isPath
            autoComplete="off"
            spellCheck={false}
            maxLength={2000}
            placeholder="Reports\2026"
          />
          <div className={styles.actions}>
            <Button type="submit" loading={isSaving} disabled={allowed.length === 0}>
              Start indexing
            </Button>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
