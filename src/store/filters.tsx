import type { ReactNode } from 'react';
import { createContext, useContext, useMemo, useState } from 'react';

import { todayKey } from '@/src/lib/datetime';
import type { MatchStatus } from '@/src/types/football';
import { useSettings } from '@/src/store/settings';

type FilterState = {
  dateKey: string;
  query: string;
  leagueIds: string[];
  statuses: MatchStatus[];
};

type FilterContextValue = FilterState & {
  setDateKey: (dateKey: string) => void;
  setQuery: (query: string) => void;
  toggleLeague: (id: string) => void;
  toggleStatus: (status: MatchStatus) => void;
  reset: () => void;
};

const FilterContext = createContext<FilterContextValue | null>(null);

export function MatchesFilterProvider({ children }: { children: ReactNode }) {
  const { timeZone } = useSettings();
  const [state, setState] = useState<FilterState>({
    dateKey: todayKey(timeZone),
    query: '',
    leagueIds: [],
    statuses: [],
  });

  const value = useMemo<FilterContextValue>(
    () => ({
      ...state,
      setDateKey: (dateKey) => setState((current) => ({ ...current, dateKey })),
      setQuery: (query) => setState((current) => ({ ...current, query })),
      toggleLeague: (id) =>
        setState((current) => ({
          ...current,
          leagueIds: current.leagueIds.includes(id)
            ? current.leagueIds.filter((item) => item !== id)
            : [...current.leagueIds, id],
        })),
      toggleStatus: (status) =>
        setState((current) => ({
          ...current,
          statuses: current.statuses.includes(status)
            ? current.statuses.filter((item) => item !== status)
            : [...current.statuses, status],
        })),
      reset: () =>
        setState({
          dateKey: todayKey(timeZone),
          query: '',
          leagueIds: [],
          statuses: [],
        }),
    }),
    [state, timeZone],
  );

  return <FilterContext.Provider value={value}>{children}</FilterContext.Provider>;
}

export function useMatchesFilter() {
  const ctx = useContext(FilterContext);
  if (!ctx) throw new Error('useMatchesFilter must be used within MatchesFilterProvider');
  return ctx;
}
