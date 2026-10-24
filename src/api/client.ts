import Constants from 'expo-constants';
import { Platform } from 'react-native';

function lanHost(): string | null {
  const extras = Constants as typeof Constants & {
    expoGoConfig?: { debuggerHost?: string | null };
  };
  const candidates = [
    extras.expoConfig?.hostUri,
    extras.expoGoConfig?.debuggerHost,
    extras.linkingUri,
  ];
  for (const value of candidates) {
    const match = String(value ?? '').match(/(\d+\.\d+\.\d+\.\d+)/);
    if (match && match[1] !== '127.0.0.1') return match[1];
  }
  return null;
}

function resolveApiUrl(): string {
  const configured = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
  if (Platform.OS === 'web') {
    return configured;
  }
  if (!/localhost|127\.0\.0\.1/.test(configured)) {
    return configured;
  }
  const host = lanHost() ?? (Platform.OS === 'android' ? '10.0.2.2' : null);
  return host ? configured.replace(/localhost|127\.0\.0\.1/g, host) : configured;
}

export const API_URL = resolveApiUrl();

/**
 * A cold API spends time ingesting fixtures and prices before its first
 * response, so reads wait longer and retry transient failures instead of
 * surfacing an error while the server is still starting.
 */
const READ_TIMEOUT_MS = 45_000;
// Creating a campaign refreshes forecasts for the fixtures it can pick from.
const WRITE_TIMEOUT_MS = 120_000;
// Spread over roughly 18s so a restarting API has time to accept connections.
const RETRY_DELAYS_MS = [700, 1500, 3000, 5000, 8000];
const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504]);

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(timer);
      reject(abortError());
    }
    if (signal?.aborted) {
      onAbort();
      return;
    }
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function abortError(): Error {
  const error = new Error('Aborted');
  error.name = 'AbortError';
  return error;
}

export function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    'name' in error &&
    (error as { name?: string }).name === 'AbortError'
  );
}

async function request(
  path: string,
  options: {
    signal?: AbortSignal;
    method?: string;
    body?: unknown;
    label: string;
    timeoutMs?: number;
    attempts?: number;
  },
): Promise<Response> {
  const { signal, method = 'GET', body, label } = options;
  const timeoutMs = options.timeoutMs ?? (method === 'GET' ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS);
  // Only reads are retried; repeating a write could create a duplicate campaign.
  const attempts = options.attempts ?? (method === 'GET' ? RETRY_DELAYS_MS.length + 1 : 1);
  let lastError: unknown = null;

  for (let attempt = 0; attempt < attempts; attempt += 1) {
    if (signal?.aborted) throw abortError();
    const controller = new AbortController();
    const onAbort = () => controller.abort();
    signal?.addEventListener('abort', onAbort, { once: true });
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(`${API_URL}${path}`, {
        method,
        signal: controller.signal,
        headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (response.ok) return response;
      if (!RETRYABLE_STATUS.has(response.status) || attempt === attempts - 1) {
        throw new Error(`${label} failed (${response.status})`);
      }
      lastError = new Error(`${label} failed (${response.status})`);
    } catch (error) {
      // The caller aborted, so stop instead of retrying.
      if (signal?.aborted) throw abortError();
      if (attempt === attempts - 1) throw error;
      lastError = error;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
    }
    await delay(RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)], signal);
  }

  throw lastError instanceof Error ? lastError : new Error(`${label} failed`);
}

export type CatalogResponse = {
  source: string;
  usingDemo: boolean;
  bundles: import('@/src/types/football').MatchBundle[];
  stakeDouble?: import('@/src/types/football').StakeDouble | null;
  campaign?: import('@/src/types/football').Campaign | null;
  weekendBoard?: import('@/src/types/football').WeekendBoard | null;
};

export async function fetchCatalog(signal?: AbortSignal, timeZone = 'UTC'): Promise<CatalogResponse> {
  const params = new URLSearchParams({ timeZone });
  const response = await request(`/v1/matches?${params.toString()}`, {
    signal,
    label: 'Catalog request',
  });
  return response.json();
}

export type BoardPick = {
  match_id: string;
  label: string;
  home: string;
  away: string;
  competition_id: string;
  competition: string;
  kickoff_utc: string;
  market: string;
  family: string;
  selection: string;
  pick: string;
  book: string;
  odds: number;
  probability: number;
  lower: number | null;
  tested: boolean;
  basis?: 'market' | 'market+model' | 'model_only';
  enough_data: boolean;
  good_value: boolean;
  edge: number;
  score: number;
  confidence: 'high' | 'medium' | 'low';
};

export type BoardSlip = {
  name: string;
  targetOdds: number;
  combinedOdds?: number;
  jointProbability?: number;
  book?: string;
  onTarget?: boolean;
  offTargetPercent?: number;
  includesEarlyEstimates?: boolean;
  legs?: BoardPick[];
  reason: string | null;
};

export type Board = {
  generatedAt: string;
  windowHours: number;
  matches: number;
  matchesWithPrice: number;
  duplicatesMerged: number;
  picks: BoardPick[];
  slips: BoardSlip[];
  pricesNewestAgeMinutes: number | null;
  pricesStale: boolean;
  note: string;
};

export async function fetchBoard(signal?: AbortSignal, timeZone = 'UTC'): Promise<Board> {
  const params = new URLSearchParams({ timeZone });
  const response = await request(`/v1/board?${params.toString()}`, {
    signal,
    label: 'Board request',
  });
  return response.json();
}

export async function fetchMatch(id: string, signal?: AbortSignal) {
  const response = await request(`/v1/matches/${encodeURIComponent(id)}`, {
    signal,
    label: 'Match request',
  });
  return response.json();
}

export async function fetchCampaigns(signal?: AbortSignal, timeZone = 'UTC'): Promise<import('@/src/types/football').Campaign[]> {
  const params = new URLSearchParams({ timeZone });
  const response = await request(`/v1/campaigns?${params.toString()}`, {
    signal,
    label: 'Campaign request',
  });
  return response.json();
}

export async function fetchSportyBetCode(
  campaignId: string,
  dayIndex: number,
  signal?: AbortSignal,
  refresh = true,
): Promise<import('@/src/types/football').BookingCode> {
  const params = new URLSearchParams({
    dayIndex: String(dayIndex),
    refresh: refresh ? 'true' : 'false',
  });
  const response = await request(
    `/v1/campaigns/${encodeURIComponent(campaignId)}/sportybet?${params.toString()}`,
    {
      signal,
      label: 'SportyBet code',
      attempts: 1,
      timeoutMs: READ_TIMEOUT_MS,
    },
  );
  return response.json();
}

export type CampaignPreviewSlip = {
  day: string;
  book: string;
  combinedOdds: number;
  jointProbability: number;
  legs: Array<{
    matchId: string;
    label: string;
    market: string;
    family: string;
    selection: string;
    book: string;
    odds: number;
    probability: number;
    probabilityLower: number | null;
    validated: boolean;
    basis?: 'market' | 'market+model' | 'model_only';
    valuePasses: boolean;
  }>;
};

export type CampaignPreview = {
  feasible: boolean;
  message: string | null;
  targetOdds: number;
  days: number;
  daysPreviewed: number;
  unvalidatedIncluded: boolean;
  note: string;
  correlationDiscountBasis: string;
  pricesNewestAt?: string | null;
  pricesNewestAgeMinutes?: number | null;
  pricesStale?: boolean;
  funnel?: {
    day: string;
    matches: number;
    matchesWithFreshPrice: number;
    pricesChecked: number;
    removed: Array<{ rule: string; label: string; count: number }>;
    passing: number;
    passingMatches: number;
    earlyEstimatesAvailable: number;
  };
  closest?: (CampaignPreviewSlip & { onTarget?: boolean; offTargetPercent?: number }) | null;
  slips: CampaignPreviewSlip[];
};

export async function previewCampaign(
  input: import('@/src/lib/campaignBuilder').CampaignRequest,
  signal?: AbortSignal,
): Promise<CampaignPreview> {
  const response = await request('/v1/campaigns/preview', {
    signal,
    method: 'POST',
    body: input,
    label: 'Campaign preview',
    attempts: 1,
  });
  return response.json();
}

export async function createCampaign(
  input: import('@/src/lib/campaignBuilder').CampaignRequest,
  signal?: AbortSignal,
): Promise<import('@/src/types/football').Campaign> {
  const response = await request('/v1/campaigns', {
    signal,
    method: 'POST',
    body: input,
    label: 'Campaign create',
  });
  return response.json();
}

export async function stopCampaign(id: string, timeZone = 'UTC', signal?: AbortSignal): Promise<import('@/src/types/football').Campaign> {
  const params = new URLSearchParams({ timeZone });
  const response = await request(
    `/v1/campaigns/${encodeURIComponent(id)}/stop?${params.toString()}`,
    { signal, method: 'POST', label: 'Campaign stop' },
  );
  return response.json();
}

export async function restoreCampaign(
  id: string,
  timeZone = 'UTC',
  signal?: AbortSignal,
): Promise<import('@/src/types/football').Campaign> {
  const params = new URLSearchParams({ timeZone });
  const response = await request(
    `/v1/campaigns/${encodeURIComponent(id)}/restore?${params.toString()}`,
    { signal, method: 'POST', label: 'Campaign restore' },
  );
  return response.json();
}

export async function deleteCampaign(id: string, signal?: AbortSignal): Promise<void> {
  await request(`/v1/campaigns/${encodeURIComponent(id)}`, {
    signal,
    method: 'DELETE',
    label: 'Campaign delete',
  });
}

export async function fetchPlans(signal?: AbortSignal): Promise<import('@/src/types/football').Plan[]> {
  const response = await request('/v1/plans', { signal, label: 'Plan request' });
  return response.json();
}
