import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import {
  campaignDays,
  campaignTitle,
  currentCampaignDay,
  dayIsWon,
  dayStatusCopy,
  isLiveCampaign,
} from '@/src/lib/campaign';
import { formatCampaignRange } from '@/src/lib/datetime';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

type CampaignListCardProps = {
  campaign: Campaign;
  timeZone: string;
};

export function CampaignListCard({ campaign, timeZone }: CampaignListCardProps) {
  const router = useRouter();
  const live = isLiveCampaign(campaign);
  const current = currentCampaignDay(campaign);
  const range = campaign.startDate
    ? formatCampaignRange(campaign.startDate, campaign.days, timeZone)
    : null;
  const target = (campaign.targetOdds ?? 2).toFixed(2);
  const days = campaignDays(campaign);
  const wonCount = days.filter((day) => dayIsWon(day.status)).length;
  const subtitle = live
    ? `Day ${campaign.currentDayIndex ?? 1} of ${campaign.days}${
        current ? ` · ${dayStatusCopy(current.status)}` : ''
      }`
    : `${range ? `${range} · ` : ''}${dayStatusCopy(campaign.status)}`;

  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={`${campaignTitle(campaign)}, ${subtitle}. Open campaign.`}
      onPress={() => router.push(`/campaign/${encodeURIComponent(campaign.id)}`)}
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}>
      <View style={styles.row}>
        <View style={[styles.mark, live ? styles.markLive : styles.markHistory]}>
          <Icon
            name="trophy"
            size={layout.iconControl}
            color={live ? color.accent.onPrimary : color.text.secondary}
          />
        </View>
        <View style={styles.copy}>
          <Text variant="h3">{campaignTitle(campaign)}</Text>
          <Text variant="bodySmall" tone="secondary">
            {subtitle}
          </Text>
          <Text variant="caption" tone="muted">
            Target {target}
            {wonCount > 0 ? ` · ${wonCount} day${wonCount === 1 ? '' : 's'} won` : ''}
          </Text>
        </View>
        <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    minHeight: layout.touch,
    padding: space[16],
  },
  pressed: {
    backgroundColor: color.bg.hover,
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  mark: {
    alignItems: 'center',
    borderRadius: radius.input,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  markLive: {
    backgroundColor: color.accent.primary,
  },
  markHistory: {
    backgroundColor: color.bg.elevated,
  },
  copy: {
    flex: 1,
    gap: space[4],
  },
});
