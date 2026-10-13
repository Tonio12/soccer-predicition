import type { Campaign, CampaignDay, CampaignLeg } from '@/src/types/football';

export function isLiveCampaign(campaign: Campaign) {
  return campaign.status === 'live' || campaign.status === 'open';
}

export function campaignTitle(campaign: Campaign) {
  const target = (campaign.targetOdds ?? 2).toFixed(2);
  return `${campaign.days}-day · ${target}`;
}

export function campaignDays(campaign: Campaign): CampaignDay[] {
  if (campaign.track?.length) return campaign.track;
  const groups = new Map<number, CampaignLeg[]>();
  for (const leg of campaign.legs) {
    groups.set(leg.dayIndex, [...(groups.get(leg.dayIndex) ?? []), leg]);
  }
  return [...groups.entries()]
    .sort((left, right) => left[0] - right[0])
    .map(([dayIndex, legs]) => ({
      dayIndex,
      date: campaign.startDate ?? '',
      status: legs[0]?.status ?? 'pending',
      combinedOdds: legs.reduce((total, leg) => total * leg.fairOdds, 1),
      book: campaign.book,
      legs,
    }));
}

export function currentCampaignDay(campaign: Campaign): CampaignDay | null {
  const days = campaignDays(campaign);
  const current = campaign.currentDayIndex ?? 1;
  return days.find((day) => day.dayIndex === current) ?? days[0] ?? null;
}

export function nextCampaignDay(campaign: Campaign): CampaignDay | null {
  const days = campaignDays(campaign);
  const current = campaign.currentDayIndex ?? 1;
  return days.find((day) => day.dayIndex === current + 1) ?? null;
}

export function campaignDayAt(campaign: Campaign, dayIndex: number): CampaignDay | null {
  return campaignDays(campaign).find((day) => day.dayIndex === dayIndex) ?? null;
}

export function dayIsWon(status: string) {
  return status === 'won' || status === 'complete';
}

export function campaignNeedsResultRefresh(campaign: Campaign) {
  return campaignDays(campaign).some((day) => {
    const pendingLegs =
      (day.status === 'live' || day.status === 'open') &&
      day.legs.some((leg) => leg.status === 'pending');
    const pendingCode = day.legs.length > 0 && day.sportybet?.status === 'pending';
    return pendingLegs || pendingCode;
  });
}

export function shouldFetchSportyBetCode(
  booking?: { status?: string; code?: string | null } | null,
) {
  return !(booking?.status === 'ready' && Boolean(booking.code));
}

export function wonDayKey(campaignId: string, dayIndex: number) {
  return `${campaignId}:${dayIndex}`;
}

export function firstUnseenWonFrom(
  campaigns: Campaign[],
  seen: Iterable<string>,
): { campaign: Campaign; day: CampaignDay } | null {
  const known = seen instanceof Set ? seen : new Set(seen);
  for (const campaign of campaigns) {
    for (const day of campaignDays(campaign)) {
      if (dayIsWon(day.status) && !known.has(wonDayKey(campaign.id, day.dayIndex))) {
        return { campaign, day };
      }
    }
  }
  return null;
}

export function dayHeading(day: CampaignDay | null, focusDayIndex: number): string {
  if (!day) return 'Combination';
  if (day.status === 'won') return `Day ${day.dayIndex} won`;
  if (day.status === 'lost') return `Day ${day.dayIndex} lost`;
  if (day.status === 'void') return `Day ${day.dayIndex} voided`;
  if (day.dayIndex === focusDayIndex) return 'Today’s combination';
  if (day.dayIndex === focusDayIndex + 1) return 'Tomorrow’s combination';
  return `Day ${day.dayIndex} combination`;
}

export function dayIsBrowsable(day: CampaignDay | null): boolean {
  if (!day) return false;
  return day.legs.length > 0 || ['won', 'lost', 'void', 'skipped', 'complete', 'live', 'open'].includes(day.status);
}

export function dayStatusCopy(status: string) {
  if (status === 'live') return 'Live';
  if (status === 'complete') return 'Complete';
  if (status === 'won') return 'Won';
  if (status === 'lost') return 'Lost';
  if (status === 'void') return 'Void';
  if (status === 'open') return 'Open';
  if (status === 'stopped') return 'Stopped';
  if (status === 'upcoming') return 'Opens closer to that day';
  if (status === 'skipped') return 'No qualifying combination that day';
  return status;
}

export function dayStatusTone(
  status: string,
): 'secondary' | 'warning' | 'danger' | 'muted' | 'accent' {
  if (status === 'lost') return 'danger';
  if (status === 'live') return 'warning';
  if (status === 'upcoming' || status === 'void' || status === 'skipped') return 'muted';
  if (status === 'complete' || status === 'won') return 'accent';
  return 'secondary';
}

export function legStatusCopy(status: string) {
  if (status === 'live') return 'Live';
  if (status === 'won') return 'Won';
  if (status === 'lost') return 'Lost';
  if (status === 'void') return 'Void';
  if (status === 'complete') return 'Complete';
  return 'Pending';
}

export function legStatusTone(status: string): 'muted' | 'accent' | 'danger' | 'warning' {
  if (status === 'won') return 'accent';
  if (status === 'lost') return 'danger';
  if (status === 'live') return 'warning';
  return 'muted';
}

export function parseFixture(label: string): { home: string; away: string; pick: string } {
  const [fixture, ...rest] = label.split(' · ');
  const pick = rest.join(' · ') || label;
  const [home, away] = (fixture ?? label).split(/\s+vs\s+/i);
  return { home: home?.trim() || 'Home', away: away?.trim() || 'Away', pick };
}

export function targetFit(combined: number | null | undefined, target: number): 'above' | 'below' | 'on' {
  if (combined == null || !Number.isFinite(combined) || combined <= 1) return 'on';
  if (combined > target * 1.05) return 'above';
  if (combined < target * 0.95) return 'below';
  return 'on';
}

export function combinedOdds(day: CampaignDay | null): number | null {
  if (!day) return null;
  if (day.combinedOdds != null && Number.isFinite(day.combinedOdds)) return day.combinedOdds;
  if (!day.legs.length) return null;
  return day.legs.reduce((total, leg) => total * leg.fairOdds, 1);
}
