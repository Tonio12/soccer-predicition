import AsyncStorage from '@react-native-async-storage/async-storage';

type Storage = {
  getItem: (key: string) => Promise<string | null>;
  setItem: (key: string, value: string) => Promise<unknown>;
};

export type StoredCatalog<T> = { payload: T; savedAt: string };

const VERSION = 'v1';

export function catalogKey(timeZone: string): string {
  return `catalog:${VERSION}:${timeZone}`;
}

/** Persists the last catalog so the next launch can paint it before the network answers. */
export function createCatalogStore<T>(storage: Storage, now: () => Date = () => new Date()) {
  return {
    async save(timeZone: string, payload: T): Promise<void> {
      try {
        await storage.setItem(
          catalogKey(timeZone),
          JSON.stringify({ payload, savedAt: now().toISOString() }),
        );
      } catch {
        // Storage can be full or blocked; the app works without it.
      }
    },
    async read(timeZone: string): Promise<StoredCatalog<T> | null> {
      try {
        const raw = await storage.getItem(catalogKey(timeZone));
        if (!raw) return null;
        const parsed = JSON.parse(raw) as StoredCatalog<T>;
        return parsed && parsed.payload && parsed.savedAt ? parsed : null;
      } catch {
        return null;
      }
    },
  };
}

const store = createCatalogStore<import('@/src/api/client').CatalogResponse>(AsyncStorage);

export const persistCatalog = (
  timeZone: string,
  payload: import('@/src/api/client').CatalogResponse,
) => void store.save(timeZone, payload);
export const readStoredCatalog = (timeZone: string) => store.read(timeZone);

/** "3 min", "2 h" or "4 days" since an ISO time. */
export function formatAgo(iso: string | null | undefined, now = Date.now()): string | null {
  if (!iso) return null;
  const minutes = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.floor(hours / 24)} days ago`;
}
