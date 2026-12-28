import { useEffect, useState } from 'react';
import { useGetHealthQuery, useGetStatusQuery } from '@/api/lumiApi';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';

const CHECK_EVERY_MS = 15_000;
const RETRY_EVERY_MS = 5_000;
/** How long a page waits for the first status. Usually the answer takes a tenth of this. */
const WAIT_FOR_STATUS_MS = 300;

/** Keeps checking the backend while the window is visible, and reports what needs attention. */
export function useBackendMonitor() {
  const connection = useAppSelector(selectConnectionStatus);
  const failing = connection === 'reconnecting' || connection === 'unreachable';
  const health = useGetHealthQuery(undefined, {
    pollingInterval: failing ? RETRY_EVERY_MS : CHECK_EVERY_MS,
    skipPollingIfUnfocused: true,
    refetchOnFocus: true,
  });
  const {
    data: status,
    isError,
    isLoading,
    refetch,
  } = useGetStatusQuery(undefined, { refetchOnFocus: true });

  // A banner that arrives after the page would push the page down while the user reads it.
  const [hasWaited, setHasWaited] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setHasWaited(true), WAIT_FOR_STATUS_MS);
    return () => clearTimeout(timer);
  }, []);

  // The backend is back. It may have restarted with a new key, token or settings.
  const reachableSince = useAppSelector((state) => state.connection.reachableSince);
  useEffect(() => {
    if (reachableSince !== null) void refetch();
  }, [reachableSince, refetch]);

  return {
    connection,
    status: isError ? undefined : status,
    /** True once the page can be shown without jumping. */
    isReady: hasWaited || !isLoading,
    isChecking: health.isFetching,
    checkNow: () => {
      void health.refetch();
      void refetch();
    },
  };
}
