import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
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
        <Text variant="h3">Top recommendation</Text>
        <Text variant="body" tone="secondary">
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
      <Text variant="h3">Top recommendation</Text>
      <View style={styles.card}>
        <View style={styles.main}>
          <Text variant="h3">{headlinePick ? marketTitle(headlinePick) : fallbackLabel}</Text>
          <Text variant="caption" tone="muted">
            Model estimate and bookmaker price
          </Text>
        </View>
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            Model chance
          </Text>
          <Text variant="h2" tone="accent">
            {percent != null ? `${percent}%` : '—'}
          </Text>
        </View>
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            Odds{headlinePick?.book ? ` (${headlinePick.book})` : ''}
          </Text>
          <Text variant="h2" tone="accent">
            {headlinePick?.quotedOdds != null ? headlinePick.quotedOdds.toFixed(2) : '—'}
          </Text>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  card: {
    alignItems: 'stretch',
    backgroundColor: color.accent.subtle,
    borderColor: color.border.subtle,
    borderLeftColor: color.accent.primary,
    borderLeftWidth: 4,
    borderRadius: radius.card,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[12],
    padding: space[16],
  },
  main: {
    flex: 1.4,
    gap: space[4],
    minWidth: 0,
  },
  metric: {
    borderLeftColor: color.border.subtle,
    borderLeftWidth: 1,
    flex: 1,
    gap: space[4],
    justifyContent: 'center',
    minWidth: 72,
    paddingLeft: space[12],
  },
});
