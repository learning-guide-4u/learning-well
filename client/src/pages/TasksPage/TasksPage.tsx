import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import {
  useCreateRecordMutation,
  useGetProjectsQuery,
  useGetTaskQuery,
  useGetTasksQuery,
  useLazyCountLinkedQuery,
  useUpdateRecordMutation,
} from '@/api/lumiApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import emptySearch from '@/assets/illustrations/ill-empty-search.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { PAGE_SIZES, Pagination } from '@/components/molecules/Pagination/Pagination';
import { SearchBox } from '@/components/molecules/SearchBox/SearchBox';
import { DeleteDialog, ProjectsDialog } from '@/components/organisms/ProjectsDialog/ProjectsDialog';
import { TaskForm, type TaskSave } from '@/components/organisms/TaskForm/TaskForm';
import { TaskTable } from '@/components/organisms/TaskTable/TaskTable';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useMedia, useSettled } from '@/hooks/useBrowser';
import { useTrash } from '@/hooks/useRecords';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { ListQuery, LumiRecord, Project, Task } from '@/types/api';
import { localZone, today } from '@/utils/dates';
import { clearDraft } from '@/utils/draft';
import { formatTime } from '@/utils/formatTime';
import { saveWithRetry, toFailure, type SaveResult } from '@/utils/saveWithRetry';
import styles from './TasksPage.module.scss';

/** How often to look for changes made elsewhere. Each look is recorded, so it is not more often. */
const LOOK_EVERY_MS = 60_000;

const SORTS: Record<string, { label: string; query: ListQuery }> = {
  due: { label: 'Due date, first to last', query: { sort: 'due', descending: false } },
  latest: { label: 'Due date, last to first', query: { sort: 'due', descending: true } },
  priority: { label: 'Priority, high to low', query: { sort: 'priority', descending: true } },
  title: { label: 'Title, A to Z', query: { sort: 'title', descending: false } },
  changed: { label: 'Last changed', query: { sort: 'changed', descending: true } },
};
const BEST = { value: 'best', label: 'Best match' };

export default function TasksPage() {
  const toast = useToast();
  const isWide = useMedia('(min-width: 1280px)');
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [view, setView] = useView();
  const words = useSettled(view.q);
  const { data: projects = [] } = useGetProjectsQuery();
  const [isManaging, setIsManaging] = useState(false);
  const list = useRef<HTMLDivElement>(null);

  const isSearch = words.trim() !== '';
  const sort = view.sort || (isSearch ? 'best' : 'due');
  const { data, error, isLoading, isFetching, startedTimeStamp, fulfilledTimeStamp, refetch } =
    useGetTasksQuery(
      {
        q: words || undefined,
        status: view.status || undefined,
        project_id: view.project || undefined,
        due: view.due ? today() : undefined,
        zone: view.due ? localZone() : undefined,
        ...(SORTS[sort]?.query ?? { sort: 'best' }),
        offset: (view.page - 1) * view.size,
        limit: view.size,
      },
      { refetchOnFocus: true, refetchOnMountOrArgChange: true },
    );
  const showSkeleton = useSkeleton(isLoading);

  // The task that changed last tells whether the list is out of date. Both clocks are the same one.
  const { data: latest } = useGetTasksQuery(
    { sort: 'changed', limit: 1 },
    { pollingInterval: LOOK_EVERY_MS, skipPollingIfUnfocused: true },
  );
  const { data: open } = useGetTasksQuery({ status: 'open', limit: 0 });
  const changedAt = Date.parse(latest?.items[0]?.record.updated_at ?? '');
  const isStale = !isFetching && !!startedTimeStamp && changedAt > startedTimeStamp;

  // After the last task of the last page is gone, show the page before it.
  const lastPage = Math.max(1, Math.ceil((data?.total ?? 0) / view.size));
  const isTooFar = !isFetching && data !== undefined && view.page > lastPage;
  useEffect(() => {
    if (isTooFar) setView({ page: lastPage });
  });

  const [createRecord] = useCreateRecordMutation();
  const [updateRecord] = useUpdateRecordMutation();
  const { remove } = useTrash();
  const [countLinked] = useLazyCountLinkedQuery();

  async function save({ id, baseVersion, saveId, changes, onRetry }: TaskSave) {
    const record = { kind: 'task', title: '', ...changes };
    const result = await saveWithRetry<LumiRecord>(
      () =>
        id ? updateRecord({ id, saveId, baseVersion, changes }) : createRecord({ saveId, record }),
      onRetry,
    );
    return result as SaveResult<Task>;
  }

  async function toggle(task: Task) {
    const status = task.status === 'done' ? 'open' : 'done';
    const saveId = crypto.randomUUID();
    const change = { id: task.id, saveId, baseVersion: task.version, changes: { status } };
    const result = await saveWithRetry(() => updateRecord(change));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
      return;
    }
    toast({ text: status === 'done' ? 'Task done' : 'Task open again' });
    // The task may leave the list, and the focus must not get lost with it.
    if (view.status) list.current?.focus();
  }

  async function saveProject(title: string, project?: Project) {
    const saveId = crypto.randomUUID();
    const result = await saveWithRetry(() =>
      project
        ? updateRecord({ id: project.id, saveId, baseVersion: project.version, changes: { title } })
        : createRecord({ saveId, record: { kind: 'project', title } }),
    );
    if ('failure' in result) return result.failure;
    toast({ text: project ? 'Project renamed' : 'Project added' });
    return null;
  }

  const hasFilter = isSearch || !!view.status || !!view.due || !!view.project;
  const clearFilters = () => setView({ q: '', status: '', due: '', project: '' });
  const newTask = (
    <Button icon="plus" data-shortcut="n" onClick={() => setView({ task: 'new' })}>
      New task
    </Button>
  );

  return (
    <div className={isWide && view.task ? styles.split : undefined}>
      <div ref={list} tabIndex={-1} className={styles.list}>
        <div className={styles.header}>
          <p>{latest && open && `${latest.total} tasks · ${open.total} open`}</p>
          <Button variant="secondary" icon="folder" onClick={() => setIsManaging(true)}>
            Projects
          </Button>
          {newTask}
        </div>
        <div role="search" className={styles.filters}>
          <SearchBox label="Search tasks" value={view.q} onChange={(q) => setView({ q })} />
          <Chip
            isOn={view.status === 'open'}
            onChange={(on) => setView({ status: on ? 'open' : '' })}
          >
            Open
          </Chip>
          <Chip isOn={!!view.due} onChange={(on) => setView({ due: on ? 'today' : '' })}>
            Due today
          </Chip>
          <Chip
            isOn={view.status === 'done'}
            onChange={(on) => setView({ status: on ? 'done' : '' })}
          >
            Done
          </Chip>
          <Select
            aria-label="Project"
            value={view.project}
            onChange={(event) => setView({ project: event.target.value })}
            options={[
              { value: '', label: 'All projects' },
              ...projects.map(({ id, title }) => ({ value: id, label: title })),
            ]}
          />
          <Select
            aria-label="Sort by"
            value={sort}
            onChange={(event) => setView({ sort: event.target.value })}
            options={[
              ...(isSearch ? [BEST] : []),
              ...Object.entries(SORTS).map(([value, { label }]) => ({ value, label })),
            ]}
          />
          {hasFilter && (
            <Button variant="ghost" onClick={clearFilters}>
              Clear
            </Button>
          )}
        </div>
        {data && isOffline && fulfilledTimeStamp && (
          <ListNotice icon="wifi-off">
            Showing the last list from {formatTime(fulfilledTimeStamp)}. Changes cannot be saved.
          </ListNotice>
        )}
        {data && !isOffline && (isStale || error) && (
          <ListNotice icon="refresh-cw" onRefresh={() => void refetch()}>
            {error
              ? 'This list could not be updated.'
              : 'Out of date. Something changed elsewhere.'}
          </ListNotice>
        )}
        {showSkeleton && <ListSkeleton label="Loading tasks…" />}
        {!showSkeleton && !data && error && (
          <ListState
            isProblem
            image={errorImage}
            title="Could not load tasks"
            action={
              <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
                Try again
              </Button>
            }
          >
            {toFailure(error).title} {toFailure(error).message} Nothing was changed.
          </ListState>
        )}
        {!showSkeleton && data?.total === 0 && !hasFilter && (
          <ListState image={emptyList} title="No tasks yet" action={newTask}>
            Add one, and it stays on this computer.
          </ListState>
        )}
        {!showSkeleton && data?.total === 0 && hasFilter && (
          <ListState
            image={emptySearch}
            title={isSearch ? `No matches for “${words.trim()}”` : 'No tasks fit these filters'}
            action={
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          >
            Try fewer words or remove a filter.
          </ListState>
        )}
        {!showSkeleton && data && data.items.length > 0 && (
          <>
            <TaskTable
              items={data.items}
              projects={new Map(projects.map(({ id, title }) => [id, title]))}
              openId={view.task || null}
              canSave={!isOffline}
              onOpen={({ id }) => setView({ task: id })}
              onToggle={(task) => void toggle(task)}
            />
            <Pagination
              total={data.total}
              page={view.page}
              size={view.size}
              onPage={(page) => setView({ page })}
              onSize={(size) => setView({ size, page: 1 })}
            />
          </>
        )}
      </div>
      {view.task && (
        <TaskPanel
          key={view.task}
          id={view.task === 'new' ? null : view.task}
          isModal={!isWide}
          projects={projects}
          canSave={!isOffline}
          onSave={save}
          onSaved={({ id }) => {
            toast({ text: 'Task saved' });
            if (view.task !== id) setView({ task: id });
          }}
          onDelete={remove}
          onClose={() => setView({ task: '' })}
        />
      )}
      {isManaging && (
        <ProjectsDialog
          projects={projects}
          canSave={!isOffline}
          onSave={saveProject}
          onDelete={remove}
          countTasks={async ({ id }) => (await countLinked(id)).data ?? 0}
          onClose={() => setIsManaging(false)}
        />
      )}
    </div>
  );
}

interface TaskPanelProps {
  id: string | null;
  isModal: boolean;
  projects: Project[];
  canSave: boolean;
  onSave: (save: TaskSave) => Promise<SaveResult<Task>>;
  onSaved: (task: Task) => void;
  onDelete: (task: Task) => Promise<unknown>;
  onClose: () => void;
}

/** Loads the newest version of one task and shows it beside the list. */
function TaskPanel({ id, isModal, onDelete, onClose, ...form }: TaskPanelProps) {
  const [isDeleting, setIsDeleting] = useState(false);
  const { data: task, error } = useGetTaskQuery(id ?? '', {
    skip: id === null,
    refetchOnMountOrArgChange: true,
  });
  return (
    <Dialog
      title={id ? 'Edit task' : 'New task'}
      size="side"
      isModal={isModal}
      // Moves the focus into the form once it is there.
      key={task || id === null ? 'form' : 'loading'}
      onClose={onClose}
    >
      {!task && error && <p role="alert">{toFailure(error).message}</p>}
      {(task || id === null) && (
        <TaskForm
          {...form}
          task={task ?? null}
          onClose={onClose}
          onDelete={task && (() => setIsDeleting(true))}
        />
      )}
      {task && isDeleting && (
        <DeleteDialog
          title={task.title}
          onCancel={() => setIsDeleting(false)}
          onDelete={async () => {
            const failure = await onDelete(task);
            setIsDeleting(false);
            if (failure) return;
            clearDraft(`task.${task.id}`);
            onClose();
          }}
        />
      )}
    </Dialog>
  );
}

interface ChipProps {
  isOn: boolean;
  onChange: (isOn: boolean) => void;
  children: string;
}

function Chip({ isOn, onChange, children }: ChipProps) {
  return (
    <button
      type="button"
      className={styles.chip}
      aria-pressed={isOn}
      onClick={() => onChange(!isOn)}
    >
      {isOn && <Icon name="check" size={14} />}
      {children}
    </button>
  );
}

interface View {
  q: string;
  status: '' | Task['status'];
  due: string;
  project: string;
  sort: string;
  page: number;
  size: number;
  /** The id of the open task, or "new". */
  task: string;
}

/** Keeps the view in the address, so that a reload, a bookmark and the back button all work. */
function useView(): [View, (changes: Partial<View>) => void] {
  const [params, setParams] = useSearchParams();
  const text = (name: string) => params.get(name) ?? '';
  const status = text('status');
  const size = Number(text('size'));
  const view: View = {
    q: text('q').slice(0, 200),
    status: status === 'open' || status === 'done' ? status : '',
    due: text('due'),
    project: text('project'),
    sort: text('sort') in SORTS ? text('sort') : '',
    page: Math.min(Math.max(1, Math.floor(Number(text('page'))) || 1), 10_000),
    size: PAGE_SIZES.includes(size) ? size : 20,
    task: text('task'),
  };
  const setView = (changes: Partial<View>) => {
    const next = new URLSearchParams(params);
    // Another filter gives another list, which starts at its first page.
    if (!('page' in changes) && !('task' in changes)) next.delete('page');
    for (const [name, value] of Object.entries(changes)) {
      if (value === '') next.delete(name);
      else next.set(name, String(value));
    }
    // Opening a task is a step that the back button undoes. Typing in the search is not.
    setParams(next, { replace: !('task' in changes) });
  };
  return [view, setView];
}
