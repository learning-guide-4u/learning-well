import type { ReactNode } from 'react';
import { classNames } from '@/utils/classNames';
import styles from './Pill.module.scss';

export type Tone = 'neutral' | 'success' | 'warning' | 'error' | 'dry';

interface PillProps {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
}

/** A short status in words. The colour only supports the words. */
export function Pill({ tone = 'neutral', dot = false, children }: PillProps) {
  return (
    <span className={classNames(styles.pill, styles[tone])}>
      {dot && <span className={styles.dot} aria-hidden="true" />}
      {children}
    </span>
  );
}
