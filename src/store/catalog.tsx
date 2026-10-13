import NetInfo from '@react-native-community/netinfo';
import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

import { fetchCatalog, isAbortError } from '@/src/api/client';
import { useToast } from '@/src/components/ui/Toast';
import { persistCatalog, readStoredCatalog } from '@/src/lib/catalogStore';
import { hasVisiblePick } from '@/src/lib/probabilities';
import type { Campaign, MatchBundle, StakeDouble, WeekendBoard } from '@/src/types/football';
import { useSettings } from '@/src/store/settings';

type CatalogContextValue = {
  bundles: MatchBundle[];
  stakeDouble: StakeDouble | null;
  campaign: Campaign | null;
  weekendBoard: WeekendBoard | null;
  loading: boolean;
  error: string | null;
  lastUpdated: string | null;
  offline: boolean;
  usingDemo: boolean;
  source: string;
  reload: () => void;
  /** Re-read from our backend without showing skeletons; rejects on failure. */
  refresh: () => Promise<void>;
  getBundle: (id: string) => MatchBundle | undefined;
  upsertBundle: (bundle: MatchBundle) => void;
};

const CatalogContext = createContext<CatalogContextValue | null>(null);

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { timeZone, ready } = useSettings();
  const { showToast } = useToast();
  const [bundles, setBundles] = useState<MatchBundle[]>([]);
  const [stakeDouble, setStakeDouble] = useState<StakeDouble | null>(null);
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [weekendBoard, setWeekendBoard] = useState<WeekendBoard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [usingDemo, setUsingDemo] = useState(false);
  const [source, setSource] = useState('live');
  const offlineNotice = useRef(false);
  const hasData = useRef(false);
  const loadRef = useRef<() => void>(() => undefined);
  // The first load happens while the API may still be starting, so it reports
  // failure inline rather than interrupting with a toast.
  const firstLoadDone = useRef(false);

  const applyPayload = useCallback((payload: Awaited<ReturnType<typeof fetchCatalog>>) => {
    setBundles(payload.bundles.filter(hasVisiblePick));
    setStakeDouble(payload.stakeDouble ?? null);
    setCampaign(payload.campaign ?? null);
    setWeekendBoard(payload.weekendBoard ?? null);
    setUsingDemo(payload.usingDemo);
    setSource(payload.source);
    setLastUpdated(new Date().toISOString());
    setError(null);
  }, []);

  const refresh = useCallback(async () => {
    const payload = await fetchCatalog(undefined, timeZone);
    applyPayload(payload);
    hasData.current = true;
    persistCatalog(timeZone, payload);
  }, [applyPayload, timeZone]);

  const load = useCallback(() => {
    const controller = new AbortController();
    const announceFailure = firstLoadDone.current;
    // Keep what is on screen (stored or earlier data) and refresh behind it.
    setLoading(!hasData.current);
    setError(null);

    fetchCatalog(controller.signal, timeZone)
      .then((payload) => {
        if (controller.signal.aborted) return;
        applyPayload(payload);
        hasData.current = true;
        persistCatalog(timeZone, payload);
        setLoading(false);
        firstLoadDone.current = true;
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setError("Couldn't load the latest matches");
        setLoading(false);
        firstLoadDone.current = true;
        if (announceFailure) {
          showToast("Couldn't load the latest matches", {
            tone: 'error',
            action: { label: 'Retry', onPress: () => loadRef.current() },
          });
        }
      });

    return controller;
  }, [applyPayload, showToast, timeZone]);

  loadRef.current = () => {
    load();
  };

  // Stale-while-revalidate: show the last stored catalog at once, then load fresh data.
  useEffect(() => {
    if (!ready) return undefined;
    let cancelled = false;
    readStoredCatalog(timeZone).then((stored) => {
      if (cancelled || !stored || hasData.current) return;
      applyPayload(stored.payload);
      setLastUpdated(stored.savedAt);
      hasData.current = true;
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [applyPayload, ready, timeZone]);

  useEffect(() => {
    if (!ready) return undefined;
    const controller = load();
    return () => controller.abort();
  }, [load, ready]);

  useEffect(() => {
    const sub = NetInfo.addEventListener((state) => {
      const isOffline = state.isConnected === false;
      setOffline(isOffline);
      if (isOffline && !offlineNotice.current) {
        offlineNotice.current = true;
        showToast("You're offline. Last loaded data stays on screen.", { tone: 'error' });
      }
      if (!isOffline && offlineNotice.current) {
        offlineNotice.current = false;
        loadRef.current();
      }
    });
    return () => sub();
  }, [showToast]);

  const upsertBundle = useCallback((bundle: MatchBundle) => {
    setBundles((current) => {
      const index = current.findIndex((item) => item.match.id === bundle.match.id);
      if (index === -1) return [...current, bundle];
      const next = [...current];
      next[index] = bundle;
      return next;
    });
  }, []);

  const value = useMemo(
    () => ({
      bundles,
      stakeDouble,
      campaign,
      weekendBoard,
      loading,
      error,
      lastUpdated,
      offline,
      usingDemo,
      source,
      reload: load,
      refresh,
      getBundle: (id: string) => bundles.find((bundle) => bundle.match.id === id),
      upsertBundle,
    }),
    [bundles, campaign, error, lastUpdated, load, refresh, loading, offline, source, stakeDouble, upsertBundle, usingDemo, weekendBoard],
  );

  return <CatalogContext.Provider value={value}>{children}</CatalogContext.Provider>;
}

export function useCatalog() {
  const ctx = useContext(CatalogContext);
  if (!ctx) throw new Error('useCatalog must be used within CatalogProvider');
  return ctx;
}
