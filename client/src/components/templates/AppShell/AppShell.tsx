import type { ReactNode } from 'react';
import { NavRail, type NavItem } from '@/components/organisms/NavRail/NavRail';
import styles from './AppShell.module.scss';

interface AppShellProps {
  title: string;
  navigation: NavItem[][];
  status: ReactNode;
  /** Only the most serious problem. */
  banner: ReactNode;
  children: ReactNode;
}

/** The frame around every screen: left rail, top bar, one banner and the content. */
export function AppShell({ title, navigation, status, banner, children }: AppShellProps) {
  return (
    <div className={styles.shell}>
      <title>{`${title} · Lumi`}</title>
      <a className={styles.skip} href="#content">
        Skip to content
      </a>
      <NavRail groups={navigation} />
      <div className={styles.column}>
        <header className={styles.bar}>
          <h1>{title}</h1>
          {status}
        </header>
        {banner}
        <main id="content" tabIndex={-1} className={styles.content}>
          {children}
        </main>
      </div>
    </div>
  );
}
