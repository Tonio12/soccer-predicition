import { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { CampaignHero } from '@/src/components/soccer/CampaignHero';
import { CampaignLegRow } from '@/src/components/soccer/CampaignLegRow';
import { SportyBetCode } from '@/src/components/soccer/SportyBetCode';
import { Icon } from '@/src/components/ui/Icon';
import { Landing } from '@/src/components/ui/SpringMark';
import { Text } from '@/src/components/ui/Text';
import { isBookmakerBacked } from '@/src/lib/campaignBuilder';
import {
  campaignDayAt,
  campaignDays,
  combinedOdds,
  dayHeading,
  dayIsBrowsable,
  dayIsWon,
  dayStatusCopy,
  dayStatusTone,
  targetFit,
} from '@/src/lib/campaign';
import { formatDateHeading, formatWeekdayShort, isoFromDateKey } from '@/src/lib/datetime';
import { color, layout, motion, radius, space } from '@/src/theme/tokens';
import type { Campaign, CampaignDay } from '@/src/types/football';

type CampaignDayBoardProps = {
  campaign: Campaign;
  timeZone: string;
  onMore?: () => void;
  manageable?: boolean;
  revealDayIndex?: number;
};

export function CampaignDayBoard({
  campaign,
  timeZone,
  onMore,
  manageable = true,
  revealDayIndex,
}: CampaignDayBoardProps) {
  const focusDay = campaign.currentDayIndex ?? 1;
  const days = campaignDays(campaign);
  const [selectedDayIndex, setSelectedDayIndex] = useState(focusDay);

  useEffect(() => {
    setSelectedDayIndex(focusDay);
  }, [campaign.id, focusDay]);

  useEffect(() => {
    if (revealDayIndex) setSelectedDayIndex(revealDayIndex);
  }, [revealDayIndex]);

  const selected = campaignDayAt(campaign, selectedDayIndex) ?? days[0] ?? null;
  const combined = combinedOdds(selected);
  const target = campaign.targetOdds ?? 2;
  const fit = targetFit(combined, target);
  const dateLabel = selected?.date
    ? formatDateHeading(isoFromDateKey(selected.date), timeZone)
    : null;
  const locked =
    selected != null &&
    !dayIsBrowsable(selected) &&
    selected.status === 'upcoming';

  return (
    <View style={styles.stack}>
      {manageable && onMore ? (
        <CampaignHero
          campaign={campaign}
          timeZone={timeZone}
          selectedDayIndex={selectedDayIndex}
          onSelectDay={setSelectedDayIndex}
          onMore={onMore}
        />
      ) : null}
      <DayNavigator
        campaign={campaign}
        days={days}
        selectedDayIndex={selectedDayIndex}
        focusDayIndex={focusDay}
        timeZone={timeZone}
        onSelectDay={setSelectedDayIndex}
      />
      <DayBlock
        heading={dayHeading(selected, focusDay)}
        dateLabel={dateLabel}
        day={selected}
        campaign={campaign}
        combined={combined}
        fit={fit}
        target={target}
        locked={locked}
      />
    </View>
  );
}

function DayNavigator({
  campaign,
  days,
  selectedDayIndex,
  focusDayIndex,
  timeZone,
  onSelectDay,
}: {
  campaign: Campaign;
  days: CampaignDay[];
  selectedDayIndex: number;
  focusDayIndex: number;
  timeZone: string;
  onSelectDay: (dayIndex: number) => void;
}) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      accessibilityRole="tablist"
      accessibilityLabel={`${campaignTitleSafe(campaign)} day navigator`}
      contentContainerStyle={styles.navigator}>
      {days.map((day) => {
        const selected = day.dayIndex === selectedDayIndex;
        const focus = day.dayIndex === focusDayIndex;
        const weekday = day.date
          ? formatWeekdayShort(isoFromDateKey(day.date), timeZone)
          : `D${day.dayIndex}`;
        const locked = day.status === 'upcoming' && !day.legs.length;
        return (
          <Pressable
            key={day.dayIndex}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            accessibilityLabel={`Day ${day.dayIndex}${day.date ? `, ${weekday}` : ''}. ${dayStatusCopy(day.status)}`}
            onPress={() => onSelectDay(day.dayIndex)}
            style={({ pressed }) => [
              styles.dayChip,
              selected && styles.dayChipSelected,
              pressed && styles.pressed,
            ]}>
            <Text variant="caption" tone={selected ? undefined : 'secondary'} style={selected ? styles.chipOnAccent : undefined}>
              {weekday}
            </Text>
            <Text variant="label" style={selected ? styles.chipOnAccent : undefined}>
              Day {day.dayIndex}
            </Text>
            <Text
              variant="caption"
              tone={selected ? undefined : dayStatusTone(day.status)}
              style={selected ? styles.chipOnAccentMuted : undefined}
              numberOfLines={1}>
              {locked ? 'Later' : focus ? 'Focus' : dayStatusCopy(day.status)}
            </Text>
            {locked ? <Icon name="lock" size={layout.iconControl} color={selected ? color.accent.onPrimary : color.text.muted} /> : null}
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

function campaignTitleSafe(campaign: Campaign) {
  return `${campaign.days}-day · ${(campaign.targetOdds ?? 2).toFixed(2)}`;
}

function DayBlock({
  heading,
  dateLabel,
  day,
  campaign,
  combined,
  fit,
  target,
  locked,
}: {
  heading: string;
  dateLabel: string | null;
  day: CampaignDay | null;
  campaign: Campaign;
  combined: number | null;
  fit: 'above' | 'below' | 'on';
  target: number;
  locked: boolean;
}) {
  return (
    <View style={styles.dayBlock}>
      <View style={styles.summary}>
        <View style={styles.summaryCopy}>
          <Text variant="h2">{heading}</Text>
          {dateLabel ? (
            <Text variant="bodySmall" tone="secondary">
              {dateLabel}
            </Text>
          ) : null}
          {day ? (
            <Text variant="caption" tone={dayStatusTone(day.status)}>
              {dayStatusCopy(day.status)}
            </Text>
          ) : null}
        </View>
        {combined != null ? (
          <View style={styles.total}>
            <Text variant="caption" tone="secondary">
              Combined odds
            </Text>
            <Text
              variant="score"
              tone="accent"
              accessibilityLabel={`Combined decimal odds ${combined.toFixed(2)}`}>
              {combined.toFixed(2)}
            </Text>
          </View>
        ) : null}
      </View>
      {fit !== 'on' && combined != null && day?.status === 'live' ? (
        <View style={styles.warning} accessibilityRole="alert">
          <Icon name="alert" color={color.status.warning} size={layout.iconControl} />
          <Text variant="bodySmall" tone="warning" style={styles.flex}>
            {fit === 'above' ? 'Above target' : 'Below target'} · Review before following.
          </Text>
        </View>
      ) : null}
      {locked ? (
        <View style={styles.later}>
          <Icon name="calendar" color={color.text.secondary} size={layout.iconNav} />
          <View style={styles.laterCopy}>
            <Text variant="label">Not published yet</Text>
            <Text variant="bodySmall" tone="secondary">
              Opens when that calendar window is reached. Pending is not winning.
            </Text>
          </View>
        </View>
      ) : day?.legs.length ? (
        <View>
          {day.legs.map((leg, index) => (
            <Landing
              key={`${leg.dayIndex}-${leg.matchId}`}
              delay={dayIsWon(day.status) ? index * motion.stagger : 0}
              style={styles.leg}>
              <CampaignLegRow leg={leg} book={day.book ?? campaign.book} />
            </Landing>
          ))}
          <View style={styles.code}>
            <SportyBetCode
              key={`${campaign.id}-${day.dayIndex}`}
              booking={day.sportybet}
              labels={day.legs.map((leg) => leg.label)}
              campaignId={campaign.id}
              dayIndex={day.dayIndex}
            />
          </View>
        </View>
      ) : (
        <Text variant="bodySmall" tone="secondary">
          {day?.status === 'skipped'
            ? 'No qualifying combination that day.'
            : `No combination reaches your ${target.toFixed(2)} target yet. Each pick needs at least a 70% estimated chance and bookmaker odds, using different matches.`}
        </Text>
      )}
      {day?.legs.some((leg) => leg.validated === false && !isBookmakerBacked(leg)) ? (
        <Text variant="bodySmall" tone="secondary">
          Includes early estimates: not enough past results to trust them yet.
        </Text>
      ) : null}
      <Text variant="caption" tone="muted">
        This campaign’s days are independent. Results are not guaranteed.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: space[16],
  },
  navigator: {
    gap: space[8],
    paddingVertical: space[4],
  },
  dayChip: {
    alignItems: 'center',
    backgroundColor: color.bg.elevated,
    borderRadius: radius.button,
    gap: space[4],
    minHeight: layout.touch,
    minWidth: space[64],
    paddingHorizontal: space[12],
    paddingVertical: space[8],
  },
  dayChipSelected: {
    backgroundColor: color.accent.primary,
  },
  chipOnAccent: {
    color: color.accent.onPrimary,
  },
  chipOnAccentMuted: {
    color: color.accent.onPrimary,
    opacity: 0.82,
  },
  pressed: {
    opacity: 0.88,
  },
  dayBlock: {
    gap: space[16],
  },
  summary: {
    alignItems: 'flex-start',
    flexDirection: 'row',
    gap: space[12],
  },
  summaryCopy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  total: {
    alignItems: 'flex-end',
  },
  warning: {
    alignItems: 'center',
    backgroundColor: color.status.warningSubtle,
    borderRadius: radius.button,
    flexDirection: 'row',
    gap: space[8],
    padding: space[12],
  },
  flex: {
    flex: 1,
  },
  leg: {
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  later: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[12],
    minHeight: layout.touch,
    padding: space[16],
  },
  laterCopy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  code: {
    paddingTop: space[16],
  },
});
