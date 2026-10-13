import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useRef, useState } from 'react';

import { fetchBoard, isAbortError, type Board } from '@/src/api/client';
import { createCatalogStore } from '@/src/lib/catalogStore';
import { useSettings } from '@/src/store/settings';

const store = createCatalogStore<Board>(AsyncStorage);
const KEY = (zone: string) => `board:${zone}`;

/**
 * Today's ranked picks and ready-made slips. Shows the last stored board at once, then
 * refreshes behind it, so Home opens with content instead of a spinner.
 */
export function useBoard() {
  const { timeZone, ready } = useSettings();
  const [board, setBoard] = useState<Board | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const have = useRef(false);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      const fresh = await fetchBoard(signal, timeZone);
      have.current = true;
      setBoard(fresh);
      setFailed(false);
      void store.save(KEY(timeZone), fresh);
      return fresh;
    },
    [timeZone],
  );

  useEffect(() => {
    if (!ready) return undefined;
    let cancelled = false;
    const controller = new AbortController();
    store.read(KEY(timeZone)).then((stored) => {
      if (cancelled || !stored || have.current) return;
      have.current = true;
      setBoard(stored.payload);
      setLoading(false);
    });
    load(controller.signal)
      .catch((error: unknown) => {
        if (!isAbortError(error) && !cancelled) setFailed(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [load, ready, timeZone]);

  // Refresh throws on failure so the pull-to-refresh hook can report it.
  const refresh = useCallback(async () => {
    await load();
  }, [load]);

  return { board, loading: loading && !board, failed: failed && !board, refresh };
}
