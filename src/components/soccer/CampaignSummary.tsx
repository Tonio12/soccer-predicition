import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '../ui/Icon';
import { SpringMark } from '../ui/SpringMark';
import { Text } from '../ui/Text';
import { CampaignSummarySkeleton } from '../ui/Skeleton';
import { color, layout, radius, space } from '../../theme/tokens';
import type { Campaign } from '../../types/football';
import { dayIsWon } from '../../lib/campaign';

type CampaignSummaryProps = {
  compact?: boolean;
  campaign?: Campaign | null;
  demo?: boolean;
  interactive?: boolean;
  loading?: boolean;
};

export function CampaignSummary({ campaign = null, demo = false, interactive = true, loading = false, compact = false }: CampaignSummaryProps) {
  const router = useRouter();
  const days = campaign?.days ?? 7;
  const current = campaign?.currentDayIndex ?? 3;
  if (loading && !campaign) {
    return <CampaignSummarySkeleton compact={compact} />;
  }
  const title = demo && !campaign
    ? '7-day rollover'
    : campaign
      ? campaign.name
      : 'Start a campaign';
  const body = demo && !campaign
    ? 'Day 3 of 7 · Demo campaign'
    : campaign
      ? `Day ${campaign.currentDayIndex ?? 1} of ${campaign.days} · target ${(campaign.targetOdds ?? 2).toFixed(2)}`
      : 'Pick a combined-odds target and how many days to run';

  return (
    <Pressable
      disabled={!interactive}
      accessibilityRole={interactive ? 'link' : undefined}
      accessibilityLabel={interactive ? (campaign ? 'View campaign' : 'Create a campaign') : undefined}
      onPress={() =>
        router.push(campaign ? `/campaign/${encodeURIComponent(campaign.id)}` : '/(tabs)/campaigns')
      }
      style={({ pressed }) => [styles.card, compact && styles.compact, pressed && styles.pressed]}>
      <View style={styles.row}>
        <Icon name="trophy" size={layout.iconNav} color={color.accent.primary} />
        <View style={styles.copy}>
          <Text variant="h3">{title}</Text>
          <Text variant="bodySmall" tone="secondary">{body}</Text>
        </View>
        {interactive && <Icon name="chevron" color={color.accent.primary} />}
      </View>
      {!compact && ((demo && !campaign) || campaign) ? (
        <View
          style={styles.progress}
          accessibilityLabel={campaign
            ? `Day ${current} of ${days}`
            : 'Demo progress: days 1 and 2 complete, day 3 current, days 4 to 7 upcoming'}>
          {Array.from({ length: Math.min(days, 10) }, (_, index) => {
            const day = campaign?.track?.[index];
            const won = day ? dayIsWon(day.status) || day.status === 'void' : false;
            const lost = day?.status === 'lost';
            const settled = won || lost || (!day && index < current - 1);
            const currentDay = day ? day.dayIndex === campaign?.currentDayIndex : index === current - 1;
            return (
              <View
                key={index}
                style={[
                  styles.step,
                  settled && styles.complete,
                  lost && styles.lost,
                  currentDay && styles.current,
                ]}>
                {won ? (
                  <SpringMark active>
                    <Icon name="check" size={layout.iconControl} color={color.accent.onPrimary} />
                  </SpringMark>
                ) : lost ? (
                  <Icon name="close" size={layout.iconControl} color={color.accent.onPrimary} />
                ) : (
                  <Text variant="caption" tone={currentDay ? 'accent' : 'muted'}>
                    {index + 1}
                  </Text>
                )}
              </View>
            );
          })}
        </View>
      ) : null}
      {interactive && !compact && (
        <Text variant="label" tone="accent">
          {campaign ? 'View campaign →' : 'Create campaign →'}
        </Text>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  compact: { backgroundColor: color.bg.canvas, padding: 0 },
  card: { backgroundColor: color.accent.subtle, padding: space[16], borderRadius: radius.card, gap: space[12], minHeight: layout.touch },
  row: { flexDirection: 'row', alignItems: 'center', gap: space[12] },
  copy: { flex: 1, gap: space[4] },
  progress: { flexDirection: 'row', justifyContent: 'space-between', gap: space[4], flexWrap: 'wrap' },
  step: { width: space[32], height: space[32], borderRadius: radius.pill, backgroundColor: color.bg.elevated, alignItems: 'center', justifyContent: 'center' },
  complete: { backgroundColor: color.accent.primary },
  lost: { backgroundColor: color.status.danger },
  current: { backgroundColor: color.bg.surface, borderWidth: 2, borderColor: color.accent.primary },
  pressed: { opacity: 0.8 },
});
