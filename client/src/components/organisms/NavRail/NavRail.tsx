import { useEffect, useRef } from 'react';
import { NavLink, useLocation } from 'react-router';
import logo from '@/assets/brand/logo-mark.svg';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './NavRail.module.scss';

export interface NavItem {
  path: string;
  label: string;
  icon: string;
  /** How many things go on there now. */
  badge?: number;
  /** What the number counts, for screen readers. */
  counts?: string;
}

/** Groups are divided by lines. */
export function NavRail({ groups }: { groups: NavItem[][] }) {
  const rail = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  useEffect(() => {
    // A phone cannot show all of them at once.
    const current = rail.current?.querySelector('[aria-current]');
    current?.scrollIntoView?.({ block: 'nearest', inline: 'center' });
  }, [pathname]);
  return (
    <nav ref={rail} className={styles.rail} aria-label="Main">
      <div className={styles.brand}>
        <img src={logo} alt="" width={28} height={28} />
        <span className={styles.label}>Lumi</span>
      </div>
      {groups.map((group) => (
        <ul key={group[0]?.path}>
          {group.map(({ path, label, icon, badge = 0, counts = 'active' }) => (
            <li key={path}>
              <NavLink
                to={path}
                end={path === '/'}
                title={label}
                className={({ isActive }) => classNames(styles.item, isActive && styles.active)}
              >
                <Icon name={icon} size={17} />
                <span className={styles.label}>{label}</span>
                {badge > 0 && (
                  <span className={styles.badge}>
                    {badge}
                    <span className="visually-hidden"> {counts}</span>
                  </span>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      ))}
    </nav>
  );
}
