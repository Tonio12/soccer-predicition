import NetInfo from '@react-native-community/netinfo';
import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { fetchCatalog } from '@/src/api/client';
import { buildHomeDemo } from '@/src/data/homeDemo';
import { hasVisiblePick } from '@/src/lib/probabilities';
import type { Campaign, MatchBundle, StakeDouble } from '@/src/types/football';
import { useSettings } from '@/src/store/settings';

type CatalogContextValue = {
  bundles: MatchBundle[];
  stakeDouble: StakeDouble | null;
  campaign: Campaign | null;
  loading: boolean;
  error: string | null;
  lastUpdated: string | null;
  offline: boolean;
  usingDemo: boolean;
  source: string;
  reload: (forceError?: boolean) => void;
  getBundle: (id: string) => MatchBundle | undefined;
  upsertBundle: (bundle: MatchBundle) => void;
};

const CatalogContext = createContext<CatalogContextValue | null>(null);

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { timeZone } = useSettings();
  const [bundles, setBundles] = useState<MatchBundle[]>([]);
  const [stakeDouble, setStakeDouble] = useState<StakeDouble | null>(null);
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [usingDemo, setUsingDemo] = useState(true);
  const [source, setSource] = useState('demo');

  const load = useCallback((forceError = false) => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    if (forceError) {
      setError('Catalog failed to load. Cached matches stay visible when available.');
      setLoading(false);
      return controller;
    }

    fetchCatalog(controller.signal, timeZone)
      .then((payload) => {
        setBundles(payload.bundles.filter(hasVisiblePick));
        setStakeDouble(payload.stakeDouble ?? null);
        setCampaign(payload.campaign ?? null);
        setUsingDemo(payload.usingDemo);
        setSource(payload.source);
        setLastUpdated(new Date().toISOString());
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        const fallback = buildHomeDemo();
        setBundles(fallback.bundles.filter(hasVisiblePick));
        setStakeDouble(fallback.combination);
        setCampaign(null);
        setUsingDemo(true);
        setSource('demo-fallback');
        setError('Could not reach the prediction API. Showing labeled demo data.');
        setLastUpdated(new Date().toISOString());
        setLoading(false);
      });

    return controller;
  }, [timeZone]);

  useEffect(() => {
    const controller = load();
    return () => controller.abort();
  }, [load]);

  useEffect(() => {
    const sub = NetInfo.addEventListener((state) => {
      setOffline(state.isConnected === false);
    });
    return () => sub();
  }, []);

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
      loading,
      error,
      lastUpdated,
      offline,
      usingDemo,
      source,
      reload: load,
      getBundle: (id: string) => bundles.find((bundle) => bundle.match.id === id),
      upsertBundle,
    }),
    [bundles, campaign, error, lastUpdated, load, loading, offline, source, stakeDouble, upsertBundle, usingDemo],
  );

  return <CatalogContext.Provider value={value}>{children}</CatalogContext.Provider>;
}

export function useCatalog() {
  const ctx = useContext(CatalogContext);
  if (!ctx) throw new Error('useCatalog must be used within CatalogProvider');
  return ctx;
}
