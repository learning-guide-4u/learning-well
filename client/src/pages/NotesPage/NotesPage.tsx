import { useCallback, useState } from 'react';
import { useSearchParams } from 'react-router';
import {
  useGetNoteQuery,
  useGetNotesQuery,
  useGetNoteVersionQuery,
  useGetVersionsQuery,
  useRestoreVersionMutation,
  useUpdateRecordMutation,
} from '@/api/lumiApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import emptySearch from '@/assets/illustrations/ill-empty-search.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { Marked } from '@/components/atoms/Marked';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { SearchBox } from '@/components/molecules/SearchBox/SearchBox';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { WindowedList } from '@/components/molecules/WindowedList/WindowedList';
import { NoteEditor } from '@/components/organisms/NoteEditor/NoteEditor';
import { NoteHistory } from '@/components/organisms/NoteHistory/NoteHistory';
import { DeleteDialog } from '@/components/organisms/ProjectsDialog/ProjectsDialog';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSettled } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import { nameOf, useNewNote, useTrash } from '@/hooks/useRecords';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Found, ListQuery, Note } from '@/types/api';
import { closeAutosave, type NoteSave } from '@/utils/autosave';
import { classNames } from '@/utils/classNames';
import { formatDue } from '@/utils/dates';
import { clearDraft } from '@/utils/draft';
import { formatTime } from '@/utils/formatTime';
import { saveWithRetry, toFailure, type SaveResult } from '@/utils/saveWithRetry';
import styles from './NotesPage.module.scss';

/** How many notes are loaded at once while the user scrolls. */
const CHUNK = 100;
const ROW_HEIGHT = 84;
/** Notes changed elsewhere appear by themselves. Each look is recorded, so it is not more often. */
const LOOK_EVERY_MS = 60_000;
const LOOK = {
  refetchOnFocus: true,
  refetchOnMountOrArgChange: true,
  pollingInterval: LOOK_EVERY_MS,
  skipPollingIfUnfocused: true,
};

const BEST = { value: '', label: 'Best match' };
const SORTS = [
  { value: 'changed', label: 'Last changed' },
  { value: 'oldest', label: 'Oldest change' },
  { value: 'title', label: 'Title, A to Z' },
];

export default function NotesPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [params, setParams] = useSearchParams();
  const text = (name: string) => params.get(name) ?? '';
  const openId = text('note');

  /** The view is in the address, so that a reload and the back button work. */
  function setView(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    setParams(next, { replace: !('note' in changes || 'history' in changes) });
  }

  const words = useSettled(text('q').slice(0, 200)).trim();
  const isPinned = text('tab') === 'pinned';
  const sort = SORTS.find(({ value }) => value === text('sort'))?.value ?? (words ? '' : 'changed');
  const query: ListQuery = {
    q: words || undefined,
    old_versions: (words !== '' && text('old') !== '') || undefined,
    pinned: isPinned || undefined,
    ...toOrder(sort),
  };
  const list = useNotes(query);
  const { data: all } = useGetNotesQuery({ limit: 0 });
  const { data: pinned } = useGetNotesQuery({ limit: 0, pinned: true });
  const showSkeleton = useSkeleton(list.isLoading);

  const newNoteRecord = useNewNote();

  async function create() {
    const id = await newNoteRecord.create();
    if (id) setView({ note: id, history: '', q: '', tab: '' });
  }

  const newNote = (
    <Button
      icon="plus"
      data-shortcut="n"
      disabled={isOffline}
      loading={newNoteRecord.isCreating}
      onClick={() => void create()}
    >
      New note
    </Button>
  );
  const clear = (
    <Button variant="secondary" onClick={() => setView({ q: '', tab: '', old: '' })}>
      Show all notes
    </Button>
  );

  return (
    <div className={classNames(styles.page, openId !== '' && styles.withNote)}>
      <section className={styles.list} aria-label="All notes">
        <div className={styles.bar}>
          <SegmentedControl
            label="Which notes"
            options={['all', 'pinned']}
            describe={(tab) => {
              const count = (tab === 'all' ? all : pinned)?.total;
              return `${tab} ${count ?? ''}`;
            }}
            value={isPinned ? 'pinned' : 'all'}
            onChange={(tab) => setView({ tab: tab === 'pinned' ? tab : '' })}
          />
          {newNote}
        </div>
        <SearchBox label="Search notes" value={text('q')} onChange={(q) => setView({ q })} />
        <Select
          aria-label="Sort by"
          value={sort}
          options={words ? [BEST, ...SORTS] : SORTS}
          onChange={(event) => setView({ sort: event.target.value })}
        />
        {words && (
          <label className={styles.old}>
            <input
              type="checkbox"
              checked={text('old') !== ''}
              onChange={(event) => setView({ old: event.target.checked ? '1' : '' })}
            />
            Also search older versions
          </label>
        )}
        {words && list.total !== undefined && (
          <p role="status" className={styles.results}>
            {list.total} {list.total === 1 ? 'result' : 'results'} for “{words}”
          </p>
        )}
        {isOffline && list.total !== undefined && list.loadedAt && (
          <ListNotice icon="wifi-off">
            Showing the last list from {formatTime(list.loadedAt)}.
          </ListNotice>
        )}
        {!isOffline && list.total !== undefined && list.error && (
          <ListNotice icon="refresh-cw" onRefresh={list.refetch}>
            This list could not be updated.
          </ListNotice>
        )}
        {showSkeleton && <ListSkeleton label="Loading notes…" />}
        {!showSkeleton && list.total === undefined && list.error && (
          <ListState
            isProblem
            image={errorImage}
            title="Could not load notes"
            action={
              <Button variant="secondary" icon="refresh-cw" onClick={list.refetch}>
                Try again
              </Button>
            }
          >
            {toFailure(list.error).title} {toFailure(list.error).message} Nothing was changed.
          </ListState>
        )}
        {!showSkeleton && list.total === 0 && !words && (
          <ListState
            image={emptyList}
            title={isPinned ? 'No pinned notes' : 'No notes yet'}
            action={isPinned ? clear : newNote}
          >
            {isPinned
              ? 'Pin a note to find it here quickly.'
              : 'Write one, and it stays on this computer.'}
          </ListState>
        )}
        {!showSkeleton && list.total === 0 && words && (
          <ListState image={emptySearch} title={`No matches for “${words}”`} action={clear}>
            Try fewer words, or search older versions too.
          </ListState>
        )}
        {!showSkeleton && !!list.total && (
          <WindowedList
            key={JSON.stringify(query)} // Another search starts at the top.
            label="Notes"
            count={list.total}
            rowHeight={ROW_HEIGHT}
            onRange={list.setRange}
            isActive={(index) => openId !== '' && list.item(index)?.record.id === openId}
            onOpen={(index) => {
              const found = list.item(index);
              if (!found) return;
              setView({ note: found.record.id, history: String(found.old_version ?? '') });
            }}
            renderRow={(index) => <NoteRow found={list.item(index)} />}
          />
        )}
      </section>
      {openId && (
        <NotePanel
          key={openId}
          id={openId}
          history={text('history')}
          isOffline={isOffline}
          onHistory={(history) => setView({ history })}
          onClose={() => setView({ note: '', history: '' })}
        />
      )}
      {!openId && !!list.total && (
        <p className={styles.hint}>Choose a note to read or change it.</p>
      )}
    </div>
  );
}

function toOrder(sort: string): Pick<ListQuery, 'sort' | 'descending'> {
  if (sort === '') return { sort: 'best' };
  if (sort === 'title') return { sort, descending: false };
  return { sort: 'changed', descending: sort !== 'oldest' };
}

/** Loads only the part of the list that is in view. */
function useNotes(query: ListQuery) {
  const [range, setRange] = useState({ first: 0, last: 0 });
  const chunk = (row: number) => Math.floor(row / CHUNK);
  // The rows in view are always in at most two parts.
  const [one, two] = [chunk(range.first), chunk(range.last)];
  const first = useGetNotesQuery({ ...query, offset: one * CHUNK, limit: CHUNK }, LOOK);
  const second = useGetNotesQuery(
    { ...query, offset: two * CHUNK, limit: CHUNK },
    { ...LOOK, skip: one === two },
  );
  return {
    total: first.data?.total,
    isLoading: first.isLoading,
    error: first.error,
    loadedAt: first.fulfilledTimeStamp,
    refetch: () => void first.refetch(),
    setRange: useCallback((from: number, to: number) => setRange({ first: from, last: to }), []),
    /** Undefined while the row is being loaded. */
    item: (row: number): Found<Note> | undefined => {
      const part = chunk(row) === one ? first : chunk(row) === two ? second : undefined;
      return part?.currentData?.items[row % CHUNK];
    },
  };
}

function NoteRow({ found }: { found: Found<Note> | undefined }) {
  if (!found) return <span className="visually-hidden">Loading…</span>;
  const { record, title, extract, old_version: oldVersion } = found;
  return (
    <span className={styles.row}>
      <span>
        <strong>{record.title ? <Marked parts={title} /> : 'Untitled note'}</strong>
        <span>{formatDue(record.updated_at.slice(0, 10))}</span>
      </span>
      <span>{extract.length > 0 ? <Marked parts={extract} /> : record.text.slice(0, 160)}</span>
      {oldVersion && <em>Only in version {oldVersion}</em>}
    </span>
  );
}

interface NotePanelProps {
  id: string;
  /** Empty, "open" or the number of an old version to show. */
  history: string;
  isOffline: boolean;
  onHistory: (history: string) => void;
  onClose: () => void;
}

function NotePanel({ id, history, isOffline, onHistory, onClose }: NotePanelProps) {
  const toast = useToast();
  const { data: note, error } = useGetNoteQuery(id, LOOK);
  const [updateRecord] = useUpdateRecordMutation();
  const { remove } = useTrash();
  const [isDeleting, setIsDeleting] = useState(false);

  async function save({ onRetry, ...update }: NoteSave) {
    return (await saveWithRetry(() => updateRecord(update), onRetry)) as SaveResult<Note>;
  }

  async function togglePin(current: Note) {
    const changes = { pinned: !current.pinned };
    const update = { id, saveId: crypto.randomUUID(), baseVersion: current.version, changes };
    const result = await saveWithRetry(() => updateRecord(update));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
    }
  }

  const back = (
    <Button variant="ghost" icon="arrow-left" className={styles.back} onClick={onClose}>
      All notes
    </Button>
  );
  if (!note) {
    return (
      <section className={styles.note} aria-label="Note">
        {back}
        {error && <p role="alert">{toFailure(error).message}</p>}
      </section>
    );
  }
  if (history) {
    return (
      <section className={styles.note} aria-label="Note history">
        <div className={styles.bar}>
          <Button variant="secondary" icon="arrow-left" onClick={() => onHistory('')}>
            Back to note
          </Button>
          <h2>{nameOf(note)}</h2>
        </div>
        <HistoryPanel
          id={id}
          start={Number(history) || null}
          canRestore={!isOffline}
          onRestored={() => onHistory('')}
        />
      </section>
    );
  }
  return (
    <section className={styles.note} aria-label="Note">
      {back}
      <NoteEditor
        note={note}
        canSave={!isOffline}
        onSave={save}
        onUnsaved={() =>
          toast({
            tone: 'error',
            text: `“${nameOf(note)}” has unsaved text. Open it again to save it.`,
          })
        }
        onPin={() => void togglePin(note)}
        onHistory={() => onHistory('open')}
        onDelete={() => setIsDeleting(true)}
      />
      {isDeleting && (
        <DeleteDialog
          title={nameOf(note)}
          onCancel={() => setIsDeleting(false)}
          onDelete={async () => {
            await closeAutosave(id); // The last words go to the trash too, and can come back.
            const failure = await remove(note);
            setIsDeleting(false);
            if (failure) return;
            clearDraft(`note.${id}`);
            onClose();
          }}
        />
      )}
    </section>
  );
}

interface HistoryPanelProps {
  id: string;
  start: number | null;
  canRestore: boolean;
  onRestored: () => void;
}

function HistoryPanel({ id, start, canRestore, onRestored }: HistoryPanelProps) {
  const toast = useToast();
  const [everySave, setEverySave] = useState(false);
  const { data: versions, error } = useGetVersionsQuery(
    { id, everySave },
    { refetchOnMountOrArgChange: true },
  );
  const [chosen, setChosen] = useState<[number, number] | null>(null);
  const current = versions?.[0]?.number ?? 0;
  const [before, after] = chosen ?? [start ?? versions?.[1]?.number ?? current, current];
  const skip = !versions;
  const { currentData: older } = useGetNoteVersionQuery({ id, number: before }, { skip });
  const { currentData: newer } = useGetNoteVersionQuery({ id, number: after }, { skip });
  const [restoreVersion, { isLoading }] = useRestoreVersionMutation();

  async function restore() {
    const target = { id, number: before, baseVersion: current, saveId: crypto.randomUUID() };
    const result = await saveWithRetry(() => restoreVersion(target));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not restored. ${result.failure.title}` });
      return;
    }
    toast({ text: `Version ${before} is back, as version ${result.data.version}` });
    onRestored();
  }

  if (error) return <p role="alert">{toFailure(error).message}</p>;
  if (!versions) return null;
  return (
    <NoteHistory
      versions={versions}
      before={older}
      after={newer}
      beforeNumber={before}
      afterNumber={after}
      canRestore={canRestore}
      isRestoring={isLoading}
      everySave={everySave}
      onEverySave={setEverySave}
      onCompare={(one, other) => setChosen([one, other])}
      onRestore={() => void restore()}
    />
  );
}
