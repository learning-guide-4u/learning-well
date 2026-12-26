import { NavLink } from 'react-router';
import logo from '@/assets/brand/logo-mark.svg';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './NavRail.module.scss';

export interface NavItem {
  path: string;
  label: string;
  icon: string;
}

/** Groups are divided by lines. */
export function NavRail({ groups }: { groups: NavItem[][] }) {
  return (
    <nav className={styles.rail} aria-label="Main">
      <div className={styles.brand}>
        <img src={logo} alt="" width={28} height={28} />
        <span className={styles.label}>Lumi</span>
      </div>
      {groups.map((group) => (
        <ul key={group[0]?.path}>
          {group.map(({ path, label, icon }) => (
            <li key={path}>
              <NavLink
                to={path}
                end
                title={label}
                className={({ isActive }) => classNames(styles.item, isActive && styles.active)}
              >
                <Icon name={icon} size={17} />
                <span className={styles.label}>{label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      ))}
    </nav>
  );
}
