import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';

import { campaignDays, firstUnseenWonFrom } from '@/src/lib/campaign';
import type { Campaign, CampaignDay } from '@/src/types/football';

const STORAGE_KEY = 'soccer.campaign-day-won';

export type CampaignWin = {
  campaign: Campaign;
  day: CampaignDay;
};

async function loadSeen(): Promise<Set<string>> {
  try {
    const raw = await AsyncStorage.getItem(STORAGE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw) as unknown;
    return new Set(Array.isArray(parsed) ? parsed.filter((item) => typeof item === 'string') : []);
  } catch {
    return new Set();
  }
}

async function persistSeen(seen: Set<string>) {
  await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify([...seen]));
}

export async function markWonDaySeen(campaignId: string, dayIndex: number) {
  const seen = await loadSeen();
  seen.add(`${campaignId}:${dayIndex}`);
  await persistSeen(seen);
}

/**
 * Plays the day-won moment once per settled day, only while this screen is focused,
 * so a background tab cannot consume the animation unseen.
 */
export function useUnseenCampaignWin(campaigns: Campaign[]): {
  win: CampaignWin | null;
  dismiss: () => void;
} {
  const [win, setWin] = useState<CampaignWin | null>(null);
  const campaignsRef = useRef(campaigns);
  campaignsRef.current = campaigns;
  const signature = campaigns
    .map(
      (campaign) =>
        `${campaign.id}:${campaignDays(campaign)
          .map((day) => `${day.dayIndex}:${day.status}`)
          .join(',')}`,
    )
    .join('|');

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      loadSeen().then((seen) => {
        if (cancelled) return;
        setWin(firstUnseenWonFrom(campaignsRef.current, seen));
      });
      return () => {
        cancelled = true;
        setWin(null);
      };
    }, [signature]),
  );

  const dismiss = useCallback(() => {
    const current = win;
    setWin(null);
    if (!current) return;
    markWonDaySeen(current.campaign.id, current.day.dayIndex).catch(() => undefined);
  }, [win]);

  return { win, dismiss };
}
