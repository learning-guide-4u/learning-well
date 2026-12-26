import { useEffect, useState } from 'react';

const DELAY_MS = 150;
const MINIMUM_MS = 400;

/** Shows a placeholder only for slow loads, and then long enough that it does not flicker. */
export function useSkeleton(isLoading: boolean): boolean {
  const [shownAt, setShownAt] = useState<number | null>(null);

  useEffect(() => {
    if (isLoading === (shownAt !== null)) return;
    const wait = shownAt === null ? DELAY_MS : shownAt + MINIMUM_MS - Date.now();
    const timer = setTimeout(() => setShownAt(isLoading ? Date.now() : null), Math.max(0, wait));
    return () => clearTimeout(timer);
  }, [isLoading, shownAt]);

  return shownAt !== null;
}
