import { useState } from 'react';
import { Link } from 'react-router';
import { useGetApprovalsQuery } from '@/api/safetyApi';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ApprovalCard, inGroups, titleOf } from './ApprovalCard';
import styles from './ApprovalCard.module.scss';

/**
 * Asks on any screen as soon as an assistant needs a yes. Closing it decides nothing: the question
 * stays on the approvals screen until its time is over.
 */
export default function ApprovalPopup({ openedAt }: { openedAt: number }) {
  const [aside, setAside] = useState<string[]>([]);
  const { data = [] } = useGetApprovalsQuery({ status: ['waiting'] });
  // An older question was asked before this window opened. The number in the menu tells about it.
  const fresh = data.filter(
    ({ id, created_at: at }) => Date.parse(at) >= openedAt - 5_000 && !aside.includes(id),
  );
  const [group] = inGroups(fresh);
  if (!group) return null;
  const close = () => setAside((ids) => [...ids, ...group.map(({ id }) => id)]);
  return (
    <Dialog key={group[0]?.id} title={titleOf(group)} onClose={close}>
      {/* The focus is not on a button, because the user may be typing at this moment. */}
      <p tabIndex={-1} data-autofocus className={styles.hint}>
        Nothing has happened yet. Your answer decides.
      </p>
      <ApprovalCard operations={group} onDecided={close} />
      <Link to="/approvals" className={styles.later} onClick={close}>
        Decide later, or one by one
      </Link>
    </Dialog>
  );
}
