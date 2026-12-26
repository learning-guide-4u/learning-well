import type { ReactNode } from 'react';
import logo from '@/assets/brand/logo-mark.svg';
import styles from './CenteredCard.module.scss';

interface CenteredCardProps {
  title: string;
  children: ReactNode;
}

/** One card in the middle of the window, for screens outside the main app. */
export function CenteredCard({ title, children }: CenteredCardProps) {
  return (
    <main className={styles.page}>
      <section className={styles.card}>
        <header className={styles.header}>
          <img src={logo} alt="" width={32} height={32} />
          <h1>{title}</h1>
        </header>
        {children}
      </section>
    </main>
  );
}
