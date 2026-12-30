import { useState } from 'react';
import { Link } from 'react-router';
import { useUpdateSettingsMutation } from '@/api/lumiApi';
import { useGetApprovalsQuery, useGetSafetyQuery } from '@/api/safetyApi';
import emptyInbox from '@/assets/illustrations/ill-empty-inbox.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import {
  ApprovalCard,
  inGroups,
  titleOf,
  useDecision,
  useUndo,
} from '@/components/organisms/ApprovalCard/ApprovalCard';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Operation, OperationStatus } from '@/types/safety';
import { STATUS } from '@/utils/safety';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './ApprovalsPage.module.scss';

const PAST: OperationStatus[] = ['approved', 'done', 'failed', 'denied', 'expired', 'undone'];
const SHOWN = 20;

/** Everything that needs a yes, what a dry run has shown, and what was done, with a way back. */
export default function ApprovalsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const always = { refetchOnMountOrArgChange: true };
  const { data: waiting, error, isLoading, refetch } = useGetApprovalsQuery({ status: ['waiting'] }, always); // prettier-ignore
  const { data: would = [] } = useGetApprovalsQuery({ status: ['would'] }, always);
  const { data: past = [] } = useGetApprovalsQuery({ status: PAST }, always);
  const showSkeleton = useSkeleton(isLoading);

  if (showSkeleton) return <ListSkeleton label="Loading what waits for you…" />;
  if (!waiting) {
    return error ? (
      <NotLoaded title="Could not load the approvals" error={error} onRetry={refetch} />
    ) : null;
  }
  return (
    <div className={styles.page}>
      <DrySwitch canSave={!isOffline} />
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      <section aria-labelledby="waiting">
        <h2 id="waiting">Waiting for you</h2>
        {waiting.length === 0 ? (
          <ListState image={emptyInbox} title="Nothing waits for you">
            When a <Link to="/rules">rule</Link> says “ask first”, the question comes here. No
            answer in time counts as no.
          </ListState>
        ) : (
          <Groups operations={waiting} />
        )}
      </section>
      {would.length > 0 && <Would operations={would} />}
      {past.length > 0 && <Past operations={past} canSave={!isOffline} />}
    </div>
  );
}

function Groups({ operations, isDry }: { operations: Operation[]; isDry?: boolean }) {
  return (
    <ul className={styles.cards}>
      {inGroups(operations).map((group) => (
        <li key={group[0]?.id}>
          <h3>{titleOf(group, isDry)}</h3>
          <ApprovalCard operations={group} isDry={isDry} />
        </li>
      ))}
    </ul>
  );
}

function DrySwitch({ canSave }: { canSave: boolean }) {
  const { data: safety } = useGetSafetyQuery();
  const [updateSettings, { isLoading }] = useUpdateSettingsMutation();
  const toast = useToast();

  async function change(value: boolean) {
    const result = await saveWithRetry(() => updateSettings({ dry_run: value }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  return (
    <label className={styles.dry} data-on={safety?.dry_run || undefined}>
      <input
        type="checkbox"
        role="switch"
        checked={safety?.dry_run ?? false}
        disabled={!canSave || !safety || isLoading}
        onChange={(event) => void change(event.target.checked)}
      />
      <span>
        <strong>Dry run</strong>
        <small>
          The assistants show what they would do, and do nothing. What you do yourself still works.
        </small>
      </span>
    </label>
  );
}

function Would({ operations }: { operations: Operation[] }) {
  const { data: safety } = useGetSafetyQuery();
  const send = useDecision();
  const toast = useToast();
  const [isBusy, setIsBusy] = useState(false);

  async function decide(decision: 'approve' | 'deny') {
    setIsBusy(true);
    const problem = await send(operations, decision);
    setIsBusy(false);
    if (problem) toast({ tone: 'error', text: `Not done. ${problem}` });
  }

  return (
    <section aria-labelledby="would" className={styles.would}>
      <div className={styles.head}>
        <h2 id="would">What Lumi would do</h2>
        <Pill tone="dry" dot>
          Dry run. Nothing was changed.
        </Pill>
        {operations.length > 1 && (
          <span>
            <Button variant="ghost" loading={isBusy} onClick={() => void decide('deny')}>
              Discard all
            </Button>
            <Button
              variant="secondary"
              icon="play"
              disabled={safety?.dry_run}
              loading={isBusy}
              onClick={() => void decide('approve')}
            >
              Run all for real
            </Button>
          </span>
        )}
      </div>
      <Groups operations={operations} isDry />
    </section>
  );
}

function Past({ operations, canSave }: { operations: Operation[]; canSave: boolean }) {
  const { data: safety } = useGetSafetyQuery();
  const undo = useUndo();
  const [busy, setBusy] = useState('');
  const [isLong, setIsLong] = useState(false);
  const shown = isLong ? operations : operations.slice(0, SHOWN);
  return (
    <section aria-labelledby="past">
      <h2 id="past">What the assistants did</h2>
      <p>
        The newest first. The whole story is in the <Link to="/audit">audit log</Link>.
      </p>
      <ul className={styles.past}>
        {shown.map((operation) => {
          const [tone, label] = STATUS[operation.status];
          return (
            <li key={operation.id}>
              <div>
                <strong>{operation.title}</strong>
                <small>
                  {[
                    safety?.names[operation.who] ?? operation.who,
                    whenOf(operation.decided_at ?? operation.created_at),
                    operation.problem || operation.detail,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </small>
              </div>
              <Pill tone={tone} dot>
                {label}
              </Pill>
              {operation.can_undo && (
                <Button
                  variant="secondary"
                  icon="undo-2"
                  aria-label={`Undo: ${operation.title}`}
                  disabled={!canSave}
                  loading={busy === operation.id}
                  onClick={() => {
                    setBusy(operation.id);
                    void undo(operation).finally(() => setBusy(''));
                  }}
                >
                  Undo
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      {operations.length > shown.length && (
        <Button variant="ghost" onClick={() => setIsLong(true)}>
          Show {operations.length - shown.length} more
        </Button>
      )}
    </section>
  );
}
