import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';

import { useToast } from '@/src/components/ui/Toast';

const KEY = 'soccer-predictions.saved-ids';

type SavedContextValue = {
  savedIds: string[];
  isSaved: (id: string) => boolean;
  toggleSaved: (id: string, label: string) => void;
};

const SavedContext = createContext<SavedContextValue | null>(null);

export function SavedProvider({ children }: { children: ReactNode }) {
  const { showToast } = useToast();
  const [savedIds, setSavedIds] = useState<string[]>([]);

  useEffect(() => {
    AsyncStorage.getItem(KEY).then((raw) => {
      if (!raw) return;
      try {
        const parsed = JSON.parse(raw) as string[];
        if (Array.isArray(parsed)) setSavedIds(parsed);
      } catch {
        /* ignore corrupt cache */
      }
    });
  }, []);

  const persist = useCallback((ids: string[]) => {
    setSavedIds(ids);
    AsyncStorage.setItem(KEY, JSON.stringify(ids)).catch(() => undefined);
  }, []);

  const toggleSaved = useCallback(
    (id: string, label: string) => {
      setSavedIds((current) => {
        const exists = current.includes(id);
        const next = exists ? current.filter((item) => item !== id) : [...current, id];
        AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => {
          showToast("Couldn't update saved picks", { tone: 'error' });
        });
        if (exists) {
          showToast('Removed from saved', {
            action: {
              label: 'Undo',
              onPress: () => persist([...next, id]),
            },
          });
        } else {
          showToast('Prediction saved', { tone: 'success' });
        }
        return next;
      });
    },
    [persist, showToast],
  );

  const value = useMemo(
    () => ({
      savedIds,
      isSaved: (id: string) => savedIds.includes(id),
      toggleSaved,
    }),
    [savedIds, toggleSaved],
  );

  return <SavedContext.Provider value={value}>{children}</SavedContext.Provider>;
}

export function useSaved() {
  const ctx = useContext(SavedContext);
  if (!ctx) throw new Error('useSaved must be used within SavedProvider');
  return ctx;
}
