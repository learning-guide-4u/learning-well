import type { ReactNode } from 'react';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { toFailure } from '@/utils/saveWithRetry';
import styles from './ListState.module.scss';

interface ListStateProps {
  image: string;
  title: string;
  /** Read aloud at once, for a problem. */
  isProblem?: boolean;
  action?: ReactNode;
  children: ReactNode;
}

/** What a list shows when it has nothing to show, and what the user can do about it. */
export function ListState({ image, title, isProblem, action, children }: ListStateProps) {
  return (
    <div className={styles.state} role={isProblem ? 'alert' : undefined}>
      <img src={image} alt="" width={160} height={120} />
      <h2>{title}</h2>
      <p>{children}</p>
      {action}
    </div>
  );
}

/** Grey bars in the shape of the rows, so that nothing jumps when the data arrives. */
export function ListSkeleton({ label, rows = 6 }: { label: string; rows?: number }) {
  return (
    <div role="status" className={styles.skeleton}>
      <span className="visually-hidden">{label}</span>
      {Array.from({ length: rows }, (_, row) => (
        <div key={row}>
          <span />
          <span />
          <span />
        </div>
      ))}
    </div>
  );
}

interface ListNoticeProps {
  icon: string;
  onRefresh?: () => void;
  children: ReactNode;
}

/** A line above a list that is not up to date. */
export function ListNotice({ icon, onRefresh, children }: ListNoticeProps) {
  return (
    <div role="status" className={styles.notice}>
      <Icon name={icon} />
      <p>{children}</p>
      {onRefresh && (
        <Button variant="ghost" onClick={onRefresh}>
          Refresh
        </Button>
      )}
    </div>
  );
}

interface NotLoadedProps {
  title: string;
  error: unknown;
  onRetry: () => unknown;
}

/** A list or a page that could not be loaded, with the reason. */
export function NotLoaded({ title, error, onRetry }: NotLoadedProps) {
  const failure = toFailure(error);
  return (
    <ListState
      isProblem
      image={errorImage}
      title={title}
      action={
        <Button variant="secondary" icon="refresh-cw" onClick={() => void onRetry()}>
          Try again
        </Button>
      }
    >
      {failure.title} {failure.message}
    </ListState>
  );
}
