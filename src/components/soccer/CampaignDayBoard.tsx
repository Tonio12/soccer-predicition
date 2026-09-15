import { useRouter } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { CampaignLegRow } from '@/src/components/soccer/CampaignLegRow';
import { Button } from '@/src/components/ui/Button';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import {
  combinedOdds,
  currentCampaignDay,
  dayStatusCopy,
  dayStatusTone,
  earlierCampaignDays,
  nextCampaignDay,
  targetFit,
} from '@/src/lib/campaign';
import { formatDateHeading, formatDayMonth, isoFromDateKey } from '@/src/lib/datetime';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign, CampaignDay } from '@/src/types/football';

type CampaignDayBoardProps = {
  campaign: Campaign;
  timeZone: string;
};

export function CampaignDayBoard({ campaign, timeZone }: CampaignDayBoardProps) {
  const router = useRouter();
  const today = currentCampaignDay(campaign);
  const tomorrow = nextCampaignDay(campaign);
  const earlier = earlierCampaignDays(campaign);
  const combined = combinedOdds(today);
  const target = campaign.targetOdds ?? 2;
  const fit = targetFit(combined, target);
  const dateLabel = today?.date
    ? formatDateHeading(isoFromDateKey(today.date), timeZone)
    : null;
  const heading = today?.status === 'won' ? 'Today’s combination won'
    : today?.status === 'lost' ? 'Today’s combination lost'
    : today?.status === 'void' ? 'Today’s combination was voided'
    : today?.status === 'complete' ? 'Today’s combination is complete' : 'Today’s combination';
  const tomorrowDate = tomorrow?.date
    ? formatDayMonth(isoFromDateKey(tomorrow.date), timeZone)
    : null;
  const tomorrowOpen = Boolean(
    tomorrow && (tomorrow.legs.length > 0 || tomorrow.status === 'open' || tomorrow.status === 'live'),
  );

  return (
    <View style={styles.stack}>
      <DayBlock
        heading={heading}
        dateLabel={dateLabel}
        day={today}
        campaign={campaign}
        combined={combined}
        fit={fit}
        target={target}
        reviewLabel="Review today’s selections"
        onReview={() => router.push('/combination')}
      />
      {tomorrow ? (
        tomorrowOpen ? (
          <DayBlock
            heading="Tomorrow’s combination"
            dateLabel={tomorrowDate}
            day={tomorrow}
            campaign={campaign}
            combined={combinedOdds(tomorrow)}
            fit={targetFit(combinedOdds(tomorrow), target)}
            target={target}
            reviewLabel="Review tomorrow’s selections"
            onReview={() => router.push('/combination')}
          />
        ) : (
          <View
            accessibilityLabel={`Later combination. Available ${tomorrowDate ?? 'on a later day'}.`}
            style={styles.later}>
            <Icon name="calendar" color={color.text.secondary} size={layout.iconNav} />
            <View style={styles.laterCopy}>
              <Text variant="label">Later days</Text>
            <Text variant="bodySmall" tone="secondary">
              {tomorrowDate
                ? `From ${tomorrowDate} · opens when that calendar window is reached`
                : 'Later campaign days open as their dates approach'}
            </Text>
            </View>
          </View>
        )
      ) : null}
      {earlier.length ? (
        <View style={styles.journal}>
          <Text variant="h3">Earlier days</Text>
          <Text variant="bodySmall" tone="secondary">
            Settled against regulation-time results. Pending is not winning.
          </Text>
          {earlier.map((day) => {
            const dayCombined = combinedOdds(day);
            const dayLabel = day.date
              ? formatDateHeading(isoFromDateKey(day.date), timeZone)
              : null;
            return (
              <View key={day.dayIndex} style={styles.journalDay}>
                <View style={styles.journalHead}>
                  <View style={styles.journalCopy}>
                    <Text variant="label">
                      Day {day.dayIndex}
                      {dayLabel ? ` · ${dayLabel}` : ''}
                    </Text>
                    <Text variant="caption" tone={dayStatusTone(day.status)}>
                      {dayStatusCopy(day.status)}
                      {dayCombined != null ? ` · combined ${dayCombined.toFixed(2)}` : ''}
                    </Text>
                  </View>
                </View>
                {day.legs.length ? (
                  day.legs.map((leg) => (
                    <View key={`${leg.dayIndex}-${leg.matchId}`} style={styles.leg}>
                      <CampaignLegRow leg={leg} book={day.book ?? campaign.book} />
                    </View>
                  ))
                ) : (
                  <Text variant="bodySmall" tone="secondary">
                    No priced combination that day.
                  </Text>
                )}
              </View>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}

function DayBlock({
  heading,
  dateLabel,
  day,
  campaign,
  combined,
  fit,
  target,
  reviewLabel,
  onReview,
}: {
  heading: string;
  dateLabel: string | null;
  day: CampaignDay | null;
  campaign: Campaign;
  combined: number | null;
  fit: 'above' | 'below' | 'on';
  target: number;
  reviewLabel: string;
  onReview: () => void;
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
      {fit !== 'on' && combined != null ? (
        <View style={styles.warning} accessibilityRole="alert">
          <Icon name="alert" color={color.status.warning} size={layout.iconControl} />
          <Text variant="bodySmall" tone="warning" style={styles.flex}>
            {fit === 'above' ? 'Above target' : 'Below target'} · Review before following.
          </Text>
        </View>
      ) : null}
      {day?.legs.length ? (
        <View>
          {day.legs.map((leg) => (
            <View key={`${leg.dayIndex}-${leg.matchId}`} style={styles.leg}>
              <CampaignLegRow leg={leg} book={day.book ?? campaign.book} />
            </View>
          ))}
        </View>
      ) : (
        <Text variant="bodySmall" tone="secondary">
          No combination reaches your {target.toFixed(2)} target yet. Each pick needs at least a 70%
          model-estimated chance and bookmaker odds, using different matches.
        </Text>
      )}
      {day?.legs.some((leg) => leg.validated === false) ? (
        <Text variant="bodySmall" tone="secondary">
          Includes baseline predictions. Historical performance has not yet been validated.
        </Text>
      ) : null}
      <Button
        disabled={!day?.legs.length}
        label={reviewLabel}
        icon={<Icon name="arrow" color={color.accent.onPrimary} />}
        onPress={onReview}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: space[24],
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
  journal: {
    gap: space[16],
  },
  journalDay: {
    borderColor: color.border.subtle,
    borderTopWidth: StyleSheet.hairlineWidth,
    gap: space[8],
    paddingTop: space[16],
  },
  journalHead: {
    gap: space[4],
  },
  journalCopy: {
    gap: space[4],
  },
});
