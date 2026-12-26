import type { ReactNode } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './Notice.module.scss';

interface NoticeProps {
  tone: 'warning' | 'error';
  icon: string;
  title: string;
  children: ReactNode;
}

/** A problem and what to do about it. Screen readers announce it at once. */
export function Notice({ tone, icon, title, children }: NoticeProps) {
  return (
    <div role="alert" className={classNames(styles.notice, styles[tone])}>
      <Icon name={icon} />
      <p>
        <strong>{title}</strong> {children}
      </p>
    </div>
  );
}
