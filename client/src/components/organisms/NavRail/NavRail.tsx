import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { NavLink, useLocation } from 'react-router';
import logo from '@/assets/brand/logo-mark.svg';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { classNames } from '@/utils/classNames';
import styles from './NavRail.module.scss';

export interface NavItem {
  path: string;
  label: string;
  icon: string;
  /** How many things go on there now. */
  badge?: number;
  /** What the number counts, for screen readers. Only for what the user should look at. */
  counts?: string;
}

/** Groups are divided by lines. */
interface NavProps {
  groups: NavItem[][];
}

/** The menu at the left edge of a wide window. */
export function NavRail({ groups }: NavProps) {
  const rail = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  useEffect(() => {
    // A low window cannot show all of them at once.
    const current = rail.current?.querySelector('[aria-current]');
    current?.scrollIntoView?.({ block: 'nearest' });
  }, [pathname]);
  return (
    <nav ref={rail} className={styles.rail} aria-label="Main">
      <div className={styles.brand}>
        <img src={logo} alt="" width={28} height={28} />
        <span>Lumi</span>
      </div>
      <Links groups={groups} />
    </nav>
  );
}

/** On a phone or tablet, a button opens the same menu. */
export function NavMenu({ groups }: NavProps) {
  const [isOpen, setIsOpen] = useState(false);
  const waiting = groups
    .flat()
    .reduce((sum, { badge = 0, counts }) => sum + (counts ? badge : 0), 0);
  return (
    <>
      <button
        type="button"
        className={styles.open}
        aria-haspopup="dialog"
        aria-label={waiting ? `Menu, ${waiting} new` : 'Menu'}
        onClick={() => setIsOpen(true)}
      >
        <Icon name="menu" size={22} />
        {waiting > 0 && <span className={styles.badge}>{waiting}</span>}
      </button>
      {isOpen &&
        createPortal(
          <Dialog title="Lumi" size="menu" onClose={() => setIsOpen(false)}>
            <nav aria-label="Main menu">
              <Links groups={groups} onChoose={() => setIsOpen(false)} />
            </nav>
          </Dialog>,
          document.body, // The top bar is no place for a whole menu.
        )}
    </>
  );
}

function Links({ groups, onChoose }: NavProps & { onChoose?: () => void }) {
  const { pathname } = useLocation();
  return groups.map((group) => (
    <ul key={group[0]?.path} className={styles.group}>
      {group.map(({ path, label, icon, badge = 0, counts = 'active' }) => (
        <li key={path}>
          <NavLink
            to={path}
            end={path === '/'}
            className={({ isActive }) => classNames(styles.item, isActive && styles.active)}
            data-autofocus={path === pathname || undefined}
            onClick={onChoose}
          >
            <Icon name={icon} size={17} />
            <span>{label}</span>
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
  ));
}
