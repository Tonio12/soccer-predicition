import { StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { isBookmakerBacked } from '@/src/lib/campaignBuilder';
import { color, space } from '@/src/theme/tokens';
import type { HeadlinePick } from '@/src/types/football';

type TopRecommendationProps = {
  headlinePick?: HeadlinePick | null;
  fallbackLabel?: string | null;
};

function marketTitle(pick: HeadlinePick): string {
  const base = pick.label.split(' · ')[0]?.trim();
  return base || pick.label;
}

export function TopRecommendation({ headlinePick, fallbackLabel }: TopRecommendationProps) {
  if (!headlinePick && !fallbackLabel) {
    return (
      <View style={styles.wrap}>
        <Text variant="caption" tone="muted">
          Top recommendation
        </Text>
        <Text variant="bodySmall" tone="secondary">
          No priced recommendation for this fixture yet.
        </Text>
      </View>
    );
  }

  const percent =
    headlinePick && Number.isFinite(headlinePick.probability)
      ? Math.min(99, Math.max(1, Math.round(headlinePick.probability * 100)))
      : null;

  return (
    <View style={styles.wrap}>
      <Text variant="caption" tone="muted">
        Top recommendation
      </Text>
      <Text variant="h2" tone="accent">
        {headlinePick ? marketTitle(headlinePick) : fallbackLabel}
      </Text>
      <View style={styles.disclaimer}>
        <Text variant="caption" tone="muted">
          Estimates, not guarantees
        </Text>
        <Icon name="info" color={color.text.muted} size={16} />
      </View>
      <View style={styles.metrics}>
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            {headlinePick && isBookmakerBacked(headlinePick) ? 'Bookmaker implied' : 'Model probability'}
          </Text>
          <Text variant="h3" tone="accent">
            {percent != null ? `${percent}%` : '—'}
          </Text>
        </View>
        <View style={styles.divider} />
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            {headlinePick?.book ? `${headlinePick.book} odds` : 'Bookmaker odds'}
          </Text>
          <Text variant="h3" tone="accent">
            {headlinePick?.quotedOdds != null ? headlinePick.quotedOdds.toFixed(2) : '—'}
          </Text>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  disclaimer: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
  },
  metrics: {
    flexDirection: 'row',
    gap: space[16],
    marginTop: space[8],
  },
  metric: {
    flex: 1,
    gap: space[4],
  },
  divider: {
    backgroundColor: color.border.subtle,
    width: 1,
  },
});
