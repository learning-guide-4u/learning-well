import { useRef, useState } from 'react';
import { Link } from 'react-router';
import { useGetTrashQuery } from '@/api/lumiApi';
import { useRemoveForGoodMutation } from '@/api/safetyApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Pagination } from '@/components/molecules/Pagination/Pagination';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { nameOf, useTrash } from '@/hooks/useRecords';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { DatedItem } from '@/types/api';
import { formatDue, wallClock } from '@/utils/dates';
import { formatTime } from '@/utils/formatTime';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import styles from './TrashPage.module.scss';

const ICONS: Record<string, string> = {
  task: 'list-checks',
  note: 'sticky-note',
  project: 'folder',
  event: 'calendar',
  reminder: 'bell-ring',
  conversation: 'message-square',
  workflow: 'workflow',
  memory: 'brain',
};

const formatDate = (time: string) => formatDue(wallClock(Date.parse(time)).slice(0, 10));

/** Deleted items, which can come back, and old items that go to the trash soon. */
export default function TrashPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, fulfilledTimeStamp, refetch } = useGetTrashQuery(undefined, {
    refetchOnFocus: true,
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const { restore } = useTrash();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [wantedPage, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [toRemove, setToRemove] = useState<DatedItem | 'all' | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  async function bringBack({ record }: DatedItem) {
    setBusyId(record.id);
    const isBack = await restore(record);
    setBusyId(null);
    // The row with the button is gone, and the focus must not get lost with it.
    if (isBack) heading.current?.focus();
  }

  if (showSkeleton) return <ListSkeleton label="Loading the trash…" />;
  if (!data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load the trash"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message} Nothing was changed.
      </ListState>
    );
  }

  const { items, expiring, trash_days: days } = data;
  const page = Math.min(wantedPage, Math.max(1, Math.ceil(items.length / size)));
  return (
    <div className={styles.page}>
      {isOffline && fulfilledTimeStamp && (
        <ListNotice icon="wifi-off">
          Showing the last list from {formatTime(fulfilledTimeStamp)}. Nothing can be restored now.
        </ListNotice>
      )}
      {!isOffline && error && (
        <ListNotice icon="refresh-cw" onRefresh={() => void refetch()}>
          This list could not be updated.
        </ListNotice>
      )}
      <section aria-labelledby="deleted">
        <h2 id="deleted" ref={heading} tabIndex={-1}>
          Deleted items
        </h2>
        <p>
          Items are removed for good after {days} {days === 1 ? 'day' : 'days'}. You can change this
          in the <Link to="/settings">settings</Link>.
        </p>
        {items.length === 0 ? (
          <ListState image={emptyList} title="The trash is empty">
            What you delete waits here, so that you can bring it back.
          </ListState>
        ) : (
          <>
            <Button
              variant="ghost"
              icon="trash-2"
              disabled={isOffline}
              onClick={() => setToRemove('all')}
            >
              Empty the trash
            </Button>
            <ul className={styles.list}>
              {items.slice((page - 1) * size, page * size).map((item) => (
                <Row
                  key={item.record.id}
                  item={item}
                  dates={`Deleted: ${formatDate(item.since)} · Removed for good: ${formatDate(item.until)}`}
                >
                  <Button
                    variant="secondary"
                    icon="undo-2"
                    aria-label={`Restore ${nameOf(item.record)}`}
                    disabled={isOffline}
                    loading={busyId === item.record.id}
                    onClick={() => void bringBack(item)}
                  >
                    Restore
                  </Button>
                  <Button
                    variant="ghost"
                    icon="trash-2"
                    aria-label={`Remove ${nameOf(item.record)} for good`}
                    disabled={isOffline}
                    onClick={() => setToRemove(item)}
                  />
                </Row>
              ))}
            </ul>
            <Pagination
              total={items.length}
              page={page}
              size={size}
              onPage={setPage}
              onSize={(value) => {
                setSize(value);
                setPage(1);
              }}
            />
          </>
        )}
      </section>
      {expiring.length > 0 && (
        <section aria-labelledby="expiring">
          <h2 id="expiring">Going to the trash soon</h2>
          <p>Nobody has used these old items for a long time. Changing one keeps it.</p>
          <ul className={styles.list}>
            {expiring.map((item) => (
              <Row
                key={item.record.id}
                item={item}
                dates={`Last used: ${formatDate(item.since)} · Goes to the trash: ${formatDate(item.until)}`}
              >
                {item.record.kind === 'task' && (
                  <Link
                    to={`/tasks?task=${item.record.id}`}
                    aria-label={`Open ${nameOf(item.record)}`}
                  >
                    Open
                  </Link>
                )}
              </Row>
            ))}
          </ul>
        </section>
      )}
      {toRemove && (
        <RemoveDialog
          item={toRemove}
          count={items.length}
          onClose={() => setToRemove(null)}
          onRemoved={() => {
            setToRemove(null);
            heading.current?.focus();
          }}
        />
      )}
    </div>
  );
}

interface RemoveDialogProps {
  item: DatedItem | 'all';
  count: number;
  onClose: () => void;
  onRemoved: () => void;
}

/** Asks before something is gone for good. It opens on the safe choice. */
function RemoveDialog({ item, count, onClose, onRemoved }: RemoveDialogProps) {
  const [removeForGood, { isLoading }] = useRemoveForGoodMutation();
  const toast = useToast();
  const isAll = item === 'all';
  const what = isAll
    ? count === 1
      ? 'the item in the trash'
      : `all ${count} items in the trash`
    : `“${nameOf(item.record)}”`;

  async function remove() {
    const result = await saveWithRetry(() => removeForGood(isAll ? null : item.record.id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not removed. ${result.failure.title}` });
      return;
    }
    toast({ text: 'Removed for good' });
    onRemoved();
  }

  return (
    <Dialog title={`Remove ${what} for good?`} onClose={onClose}>
      <p>
        It also goes from the history, the backups and the words of the audit log. This cannot be
        undone.
      </p>
      <div className={styles.actions}>
        <Button variant="secondary" data-autofocus onClick={onClose}>
          Cancel
        </Button>
        <Button variant="danger" loading={isLoading} onClick={() => void remove()}>
          Remove for good
        </Button>
      </div>
    </Dialog>
  );
}

interface RowProps {
  item: DatedItem;
  dates: string;
  children: React.ReactNode;
}

function Row({ item: { record }, dates, children }: RowProps) {
  return (
    <li>
      <Icon name={ICONS[record.kind] ?? 'file-text'} />
      <div>
        <strong>{nameOf(record)}</strong>
        <span className={styles.kind}>{record.kind}</span>
        <p>{dates}</p>
      </div>
      {children}
    </li>
  );
}
