import { useEffect } from 'react';
import { useGetHealthQuery, useGetStatusQuery } from '@/api/lumiApi';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';

const CHECK_EVERY_MS = 15_000;
const RETRY_EVERY_MS = 5_000;

/** Keeps checking the backend while the window is visible, and reports what needs attention. */
export function useBackendMonitor() {
  const connection = useAppSelector(selectConnectionStatus);
  const failing = connection === 'reconnecting' || connection === 'unreachable';
  const health = useGetHealthQuery(undefined, {
    pollingInterval: failing ? RETRY_EVERY_MS : CHECK_EVERY_MS,
    skipPollingIfUnfocused: true,
    refetchOnFocus: true,
  });
  const { data: status, isError, refetch } = useGetStatusQuery(undefined, { refetchOnFocus: true });

  // The backend is back. It may have restarted with a new key, token or settings.
  const reachableSince = useAppSelector((state) => state.connection.reachableSince);
  useEffect(() => {
    if (reachableSince !== null) void refetch();
  }, [reachableSince, refetch]);

  return {
    connection,
    status: isError ? undefined : status,
    isChecking: health.isFetching,
    checkNow: () => {
      void health.refetch();
      void refetch();
    },
  };
}
