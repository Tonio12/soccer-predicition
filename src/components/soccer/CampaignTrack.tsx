import { Link } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { formatDateHeading, isoFromDateKey } from '@/src/lib/datetime';
import { color, radius, space } from '@/src/theme/tokens';
import type { Campaign, CampaignDay } from '@/src/types/football';

type CampaignTrackProps = {
  campaign: Campaign;
  timeZone: string;
  compact?: boolean;
  framed?: boolean;
};

function statusTone(status: string): 'secondary' | 'warning' | 'danger' | 'muted' | 'accent' {
  if (status === 'lost') return 'danger';
  if (status === 'live') return 'warning';
  if (status === 'upcoming') return 'muted';
  if (status === 'complete') return 'accent';
  if (status === 'void' || status === 'skipped') return 'muted';
  return 'secondary';
}

function dayCopy(status: string) {
  if (status === 'live') return 'Live';
  if (status === 'complete') return 'Complete';
  if (status === 'upcoming') return 'Unlocks after the previous day';
  if (status === 'skipped') return 'No priced combination that day';
  return status;
}

function trackDays(campaign: Campaign): CampaignDay[] {
  if (campaign.track?.length) return campaign.track;
  const groups = new Map<number, CampaignDay['legs']>();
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

export function CampaignTrack({ campaign, timeZone, compact = false, framed }: CampaignTrackProps) {
  const days = trackDays(campaign);
  const showFrame = framed ?? !compact;
  return (
    <View style={showFrame ? styles.card : styles.compact}>
      {compact ? null : (
        <>
          <Text variant="h3">{campaign.name}</Text>
          <Text variant="bodySmall" tone="secondary">
            Day {campaign.currentDayIndex ?? 1} of {campaign.days} · target {(campaign.targetOdds ?? 2).toFixed(2)} · {campaign.status}
          </Text>
          <Text variant="bodySmall" tone="secondary">
            These are bookmaker prices. This app does not take a stake and never presents a pick as
            guaranteed.
          </Text>
        </>
      )}
      {days.map((day) => {
        const combined = day.combinedOdds ?? day.legs.reduce((total, leg) => total * leg.fairOdds, 1);
        return (
          <View key={day.dayIndex} style={styles.day}>
            <Text variant="label">
              Day {day.dayIndex}
              {day.date ? ` · ${formatDateHeading(isoFromDateKey(day.date), timeZone)}` : ''}
            </Text>
            <Text variant="caption" tone={statusTone(day.status)}>
              {dayCopy(day.status)}
              {day.legs.length && Number.isFinite(combined)
                ? ` · combined ${(day.book ?? campaign.book ?? 'Bet365')} ${combined.toFixed(2)}`
                : ''}
            </Text>
            {day.legs.map((leg) => (
              <View key={`${leg.dayIndex}-${leg.matchId}`} style={styles.leg}>
                <Link href={`/match/${leg.matchId}`} accessibilityRole="link">
                  <Text variant="body">{leg.label}</Text>
                </Link>
                <Text variant="bodySmall" tone="secondary">
                  {day.book ?? campaign.book ?? 'Bet365'} {leg.fairOdds.toFixed(2)}
                  {leg.probability != null
                    ? ` · ${Math.round(leg.probability * 100)}% model probability`
                    : ''}
                </Text>
                {leg.kickoffUtc ? (
                  <Text variant="caption" tone="muted">
                    {leg.status}
                  </Text>
                ) : null}
              </View>
            ))}
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[12],
    padding: space[16],
  },
  compact: {
    gap: space[12],
  },
  day: {
    borderColor: color.border.subtle,
    borderTopWidth: 1,
    gap: space[8],
    paddingTop: space[12],
  },
  leg: {
    gap: space[4],
  },
});
