import { Link } from 'react-router';
import inbox from '@/assets/illustrations/ill-empty-inbox.svg';
import offline from '@/assets/illustrations/ill-offline.svg';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import styles from './HomePage.module.scss';

export function HomePage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  return (
    <div className={styles.page}>
      <img src={isOffline ? offline : inbox} alt="" width={240} height={180} />
      <h2>{isOffline ? 'Lumi cannot reach its backend' : greeting(new Date().getHours())}</h2>
      <p>
        {isOffline
          ? 'Start the backend from its folder. This page reconnects by itself.'
          : 'Lumi is running on this computer and is ready.'}
      </p>
      {!isOffline && <Link to="/settings">Open settings</Link>}
    </div>
  );
}

function greeting(hour: number): string {
  if (hour < 12) return 'Good morning';
  return hour < 18 ? 'Good afternoon' : 'Good evening';
}
