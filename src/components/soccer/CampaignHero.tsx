import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { campaignDays, campaignTitle } from '@/src/lib/campaign';
import { formatCampaignRange, isoFromDateKey } from '@/src/lib/datetime';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

type CampaignHeroProps = {
  campaign: Campaign;
  timeZone: string;
  onMore: () => void;
};

export function CampaignHero({ campaign, timeZone, onMore }: CampaignHeroProps) {
  const days = campaign.days;
  const current = campaign.currentDayIndex ?? 1;
  const range = campaign.startDate
    ? formatCampaignRange(campaign.startDate, days, timeZone)
    : null;
  const target = (campaign.targetOdds ?? 2).toFixed(2);

  return (
    <View style={styles.card}>
      <View style={styles.top}>
        <View style={styles.heading}>
          <View style={styles.titleRow}>
            <Text variant="h3" style={styles.onAccent} numberOfLines={2}>
              {campaignTitle(campaign)}
            </Text>
            <View style={styles.pill}>
              <Text variant="caption" style={styles.pillText}>
                Active
              </Text>
            </View>
          </View>
          <Text variant="bodySmall" style={styles.onAccentMuted}>
            {range ? `${range} · Target ${target}` : `Target ${target}`}
          </Text>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Campaign actions"
          onPress={onMore}
          style={styles.more}>
          <Icon name="more" color={color.accent.onPrimary} size={layout.iconNav} />
        </Pressable>
      </View>
      <Text variant="h3" style={styles.onAccent}>
        Day {current} of {days}
      </Text>
      <View accessibilityLabel={`Day ${current} of ${days}`} style={styles.stepper}>
        {Array.from({ length: days }, (_, index) => {
          const day = campaignDays(campaign)[index];
          const won = day ? ['complete', 'won', 'void'].includes(day.status) : false;
          const lost = day?.status === 'lost';
          const settled = won || lost || (!day && index < current - 1);
          const currentDay = index === current - 1;
          return (
            <View key={index} style={[styles.stepPair, index > 0 && styles.stepGrow]}>
              {index > 0 ? <View style={styles.line} /> : null}
              <View
                style={[
                  styles.dot,
                  settled && styles.dotSettled,
                  won && styles.dotWon,
                  lost && styles.dotLost,
                  currentDay && styles.dotCurrent,
                ]}>
                {won ? (
                  <Icon name="check" size={layout.iconControl} color={color.accent.primary} />
                ) : lost ? (
                  <Icon name="close" size={layout.iconControl} color={color.status.danger} />
                ) : currentDay ? (
                  <Text variant="caption" style={styles.stepNumber}>
                    {index + 1}
                  </Text>
                ) : null}
              </View>
            </View>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.accent.primary,
    borderRadius: radius.card,
    gap: space[16],
    padding: space[16],
  },
  top: {
    flexDirection: 'row',
    gap: space[8],
  },
  heading: {
    flex: 1,
    gap: space[8],
    minWidth: 0,
  },
  titleRow: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
  onAccent: {
    color: color.accent.onPrimary,
  },
  onAccentMuted: {
    color: color.accent.onPrimary,
    opacity: 0.82,
  },
  pill: {
    backgroundColor: editorial.onAccentMuted,
    borderRadius: radius.pill,
    paddingHorizontal: space[8],
    paddingVertical: space[4],
  },
  pillText: {
    color: color.accent.onPrimary,
  },
  more: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    margin: -space[4],
    width: layout.touch,
  },
  stepper: {
    alignItems: 'center',
    flexDirection: 'row',
  },
  stepPair: {
    alignItems: 'center',
    flexDirection: 'row',
  },
  stepGrow: {
    flex: 1,
  },
  line: {
    backgroundColor: editorial.onAccentMuted,
    flex: 1,
    height: 2,
  },
  dot: {
    alignItems: 'center',
    backgroundColor: editorial.onAccentMuted,
    borderRadius: radius.pill,
    height: space[8],
    justifyContent: 'center',
    width: space[8],
  },
  dotCurrent: {
    backgroundColor: 'transparent',
    borderColor: color.accent.onPrimary,
    borderWidth: 2,
    height: space[32],
    width: space[32],
  },
  dotSettled: {
    height: space[32],
    width: space[32],
  },
  dotWon: {
    backgroundColor: color.accent.onPrimary,
  },
  dotLost: {
    backgroundColor: color.accent.onPrimary,
  },
  stepNumber: {
    color: color.accent.onPrimary,
  },
});
