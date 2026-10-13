import { useEffect, useMemo, useRef, useState } from 'react';

import { useToast } from '@/src/components/ui/Toast';
import { createRefresher } from '@/src/lib/refresher';

/**
 * Pull-to-refresh state for one screen. `refetch` must re-read from our own backend and
 * throw on failure; a second pull while one is running is ignored.
 */
export function useRefresh(refetch: () => Promise<unknown> | unknown) {
  const { showToast } = useToast();
  const [refreshing, setRefreshing] = useState(false);
  const latest = useRef(refetch);
  latest.current = refetch;
  const toast = useRef(showToast);
  toast.current = showToast;
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const refresh = useMemo(
    () =>
      createRefresher(() => latest.current(), {
        onStart: () => setRefreshing(true),
        onEnd: () => {
          if (mounted.current) setRefreshing(false);
        },
        onError: () => toast.current("Couldn't refresh. Check your connection.", { tone: 'error' }),
      }),
    [],
  );
  return { refreshing, refresh };
}
