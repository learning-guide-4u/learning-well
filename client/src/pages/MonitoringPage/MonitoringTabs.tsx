import { NavLink } from 'react-router';
import styles from './Monitoring.module.scss';

/** The two parts of monitoring. */
export function MonitoringTabs() {
  return (
    <nav className={styles.tabs} aria-label="Monitoring">
      <NavLink to="/monitoring" end>
        Cost and runs
      </NavLink>
      <NavLink to="/monitoring/quality">Quality and health</NavLink>
    </nav>
  );
}
