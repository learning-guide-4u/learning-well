import type { ReactNode } from 'react';
import { NavMenu, NavRail, type NavItem } from '@/components/organisms/NavRail/NavRail';
import styles from './AppShell.module.scss';

interface AppShellProps {
  title: string;
  navigation: NavItem[][];
  search: ReactNode;
  status: ReactNode;
  /** What Lumi has cost today. */
  cost: ReactNode;
  /** Only the most serious problem. */
  banner: ReactNode;
  /** False while it is not yet known whether there is a banner. */
  isReady: boolean;
  children: ReactNode;
}

/** The frame around every screen: left rail, top bar, one banner and the content. */
export function AppShell(props: AppShellProps) {
  const { title, navigation, search, status, cost, banner, isReady, children } = props;
  return (
    <div className={styles.shell}>
      <title>{`${title} · Lumi`}</title>
      <a className={styles.skip} href="#content">
        Skip to content
      </a>
      <NavRail groups={navigation} />
      <div className={styles.column}>
        <header className={styles.bar}>
          <NavMenu groups={navigation} />
          <h1>{title}</h1>
          {search}
          {status}
          {cost}
        </header>
        {banner}
        <main id="content" tabIndex={-1} className={styles.content} hidden={!isReady}>
          {isReady && children}
        </main>
      </div>
    </div>
  );
}
