import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY = 'soccer-predictions.settings';

export const TIMEZONES = [
  'UTC',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Madrid',
  'Europe/Rome',
  'America/New_York',
  'America/Los_Angeles',
  'Africa/Lagos',
  'Africa/Nairobi',
] as const;

type Settings = {
  timeZone: string;
  favoriteCompetitionIds: string[];
  plan: 'daily' | 'pro';
};

type SettingsContextValue = Settings & {
  setTimeZone: (timeZone: string) => void;
  toggleFavorite: (competitionId: string) => void;
  setPlan: (plan: Settings['plan']) => void;
  isPro: boolean;
};

const SettingsContext = createContext<SettingsContextValue | null>(null);

const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>({
    timeZone: TIMEZONES.includes(deviceZone as (typeof TIMEZONES)[number]) ? deviceZone : 'UTC',
    favoriteCompetitionIds: [],
    plan: 'pro',
  });

  useEffect(() => {
    AsyncStorage.getItem(KEY).then((raw) => {
      if (!raw) return;
      try {
        const parsed = JSON.parse(raw) as Partial<Settings>;
        setSettings((current) => ({
          ...current,
          ...parsed,
          plan: parsed.plan === 'daily' ? 'daily' : 'pro',
        }));
      } catch {
        /* ignore */
      }
    });
  }, []);

  const persist = useCallback((next: Settings) => {
    setSettings(next);
    AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => undefined);
  }, []);

  const value = useMemo<SettingsContextValue>(
    () => ({
      ...settings,
      setTimeZone: (timeZone) => persist({ ...settings, timeZone }),
      setPlan: (plan) => persist({ ...settings, plan }),
      isPro: settings.plan === 'pro',
      toggleFavorite: (competitionId) => {
        const favoriteCompetitionIds = settings.favoriteCompetitionIds.includes(competitionId)
          ? settings.favoriteCompetitionIds.filter((id) => id !== competitionId)
          : [...settings.favoriteCompetitionIds, competitionId];
        persist({ ...settings, favoriteCompetitionIds });
      },
    }),
    [persist, settings],
  );

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings() {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error('useSettings must be used within SettingsProvider');
  return ctx;
}
