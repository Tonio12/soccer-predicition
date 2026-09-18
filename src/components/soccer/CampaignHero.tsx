import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { SpringMark } from '@/src/components/ui/SpringMark';
import { Text } from '@/src/components/ui/Text';
import { campaignDays, campaignTitle, dayIsWon } from '@/src/lib/campaign';
import { formatCampaignRange } from '@/src/lib/datetime';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

type CampaignHeroProps = {
  campaign: Campaign;
  timeZone: string;
  selectedDayIndex?: number;
  onSelectDay?: (dayIndex: number) => void;
  onMore: () => void;
};

export function CampaignHero({
  campaign,
  timeZone,
  selectedDayIndex,
  onSelectDay,
  onMore,
}: CampaignHeroProps) {
  const days = campaign.days;
  const focus = campaign.currentDayIndex ?? 1;
  const selected = selectedDayIndex ?? focus;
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
        Day {selected} of {days}
      </Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={`Day ${selected} of ${days}`} contentContainerStyle={styles.stepper}>
        {Array.from({ length: days }, (_, index) => {
          const dayIndex = index + 1;
          const day = campaignDays(campaign)[index];
          const won = day ? dayIsWon(day.status) || day.status === 'void' : false;
          const lost = day?.status === 'lost';
          const settled = won || lost || (!day && dayIndex < focus);
          const isSelected = dayIndex === selected;
          const isFocus = dayIndex === focus;
          const content = (
            <View
              style={[
                styles.dot,
                settled && styles.dotSettled,
                won && styles.dotWon,
                lost && styles.dotLost,
                isSelected && styles.dotSelected,
                isFocus && !isSelected && styles.dotFocus,
              ]}>
              {won ? (
                <SpringMark active>
                  <Icon name="check" size={layout.iconControl} color={color.accent.primary} />
                </SpringMark>
              ) : lost ? (
                <Icon name="close" size={layout.iconControl} color={color.status.danger} />
              ) : isSelected || isFocus ? (
                <Text variant="caption" style={styles.stepNumber}>
                  {dayIndex}
                </Text>
              ) : null}
            </View>
          );
          return (
            <View key={dayIndex} style={[styles.stepPair, index > 0 && styles.stepGrow]}>
              {index > 0 ? <View style={styles.line} /> : null}
              {onSelectDay ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={`View day ${dayIndex}`}
                  accessibilityState={{ selected: isSelected }}
                  onPress={() => onSelectDay(dayIndex)}
                  style={styles.dotHit}>
                  {content}
                </Pressable>
              ) : (
                content
              )}
            </View>
          );
        })}
      </ScrollView>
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
  dotHit: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    minWidth: layout.touch,
  },
  dot: {
    alignItems: 'center',
    backgroundColor: editorial.onAccentMuted,
    borderRadius: radius.pill,
    height: space[8],
    justifyContent: 'center',
    width: space[8],
  },
  dotSelected: {
    backgroundColor: 'transparent',
    borderColor: color.accent.onPrimary,
    borderWidth: 2,
    height: space[32],
    width: space[32],
  },
  dotFocus: {
    height: space[24],
    width: space[24],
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
