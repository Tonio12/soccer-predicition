import Constants from 'expo-constants';
import { Platform } from 'react-native';

function resolveApiUrl(): string {
  const configured = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
  if (Platform.OS === 'web') {
    return configured;
  }
  const hostUri = Constants.expoConfig?.hostUri ?? Constants.linkingUri ?? '';
  const lanHost = String(hostUri).match(/(\d+\.\d+\.\d+\.\d+)/)?.[1];
  if (lanHost && /localhost|127\.0\.0\.1/.test(configured)) {
    return configured.replace(/localhost|127\.0\.0\.1/g, lanHost);
  }
  return configured;
}

export const API_URL = resolveApiUrl();

export type CatalogResponse = {
  source: string;
  usingDemo: boolean;
  bundles: import('@/src/types/football').MatchBundle[];
  stakeDouble?: import('@/src/types/football').StakeDouble | null;
  campaign?: import('@/src/types/football').Campaign | null;
};

export async function fetchCatalog(signal?: AbortSignal, timeZone = 'UTC'): Promise<CatalogResponse> {
  const params = new URLSearchParams({ timeZone });
  const response = await fetch(`${API_URL}/v1/matches?${params.toString()}`, { signal });
  if (!response.ok) {
    throw new Error(`Catalog request failed (${response.status})`);
  }
  return response.json();
}

export async function fetchMatch(id: string, signal?: AbortSignal) {
  const response = await fetch(`${API_URL}/v1/matches/${encodeURIComponent(id)}`, { signal });
  if (!response.ok) {
    throw new Error(`Match request failed (${response.status})`);
  }
  return response.json();
}

export async function fetchCampaigns(signal?: AbortSignal, timeZone = 'UTC'): Promise<import('@/src/types/football').Campaign[]> {
  const params = new URLSearchParams({ timeZone });
  const response = await fetch(`${API_URL}/v1/campaigns?${params.toString()}`, { signal });
  if (!response.ok) {
    throw new Error(`Campaign request failed (${response.status})`);
  }
  return response.json();
}

export async function createCampaign(
  input: { targetOdds: number; days: number; timeZone: string },
  signal?: AbortSignal,
): Promise<import('@/src/types/football').Campaign> {
  const response = await fetch(`${API_URL}/v1/campaigns`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
    signal,
  });
  if (!response.ok) {
    throw new Error(`Campaign create failed (${response.status})`);
  }
  return response.json();
}

export async function stopCampaign(id: string, timeZone = 'UTC', signal?: AbortSignal): Promise<import('@/src/types/football').Campaign> {
  const params = new URLSearchParams({ timeZone });
  const response = await fetch(`${API_URL}/v1/campaigns/${encodeURIComponent(id)}/stop?${params.toString()}`, {
    method: 'POST',
    signal,
  });
  if (!response.ok) {
    throw new Error(`Campaign stop failed (${response.status})`);
  }
  return response.json();
}

export async function restoreCampaign(
  id: string,
  timeZone = 'UTC',
  signal?: AbortSignal,
): Promise<import('@/src/types/football').Campaign> {
  const params = new URLSearchParams({ timeZone });
  const response = await fetch(
    `${API_URL}/v1/campaigns/${encodeURIComponent(id)}/restore?${params.toString()}`,
    {
      method: 'POST',
      signal,
    },
  );
  if (!response.ok) {
    throw new Error(`Campaign restore failed (${response.status})`);
  }
  return response.json();
}

export async function deleteCampaign(id: string, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`${API_URL}/v1/campaigns/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    signal,
  });
  if (!response.ok) {
    throw new Error(`Campaign delete failed (${response.status})`);
  }
}

export async function fetchPlans(signal?: AbortSignal): Promise<import('@/src/types/football').Plan[]> {
  const response = await fetch(`${API_URL}/v1/plans`, { signal });
  if (!response.ok) {
    throw new Error(`Plan request failed (${response.status})`);
  }
  return response.json();
}
