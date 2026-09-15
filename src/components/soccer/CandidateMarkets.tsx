import { StyleSheet, View } from 'react-native';

import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import type { MarketCandidate } from '@/src/types/football';

type CandidateMarketsProps = {
  candidates: MarketCandidate[];
  isPro: boolean;
};

const STATUS_LABEL: Record<string, string> = {
  published: 'Published',
  priced: 'Priced',
  withheld: 'Withheld',
  unpriced: 'Unpriced',
};

export function CandidateMarkets({ candidates, isPro }: CandidateMarketsProps) {
  const visible = candidates.filter((item) => isPro || !item.isProMarket);
  const hiddenPro = candidates.some((item) => item.isProMarket);

  return (
    <View style={styles.wrap}>
      <Text variant="h3">Other model markets</Text>
      <Text variant="bodySmall" tone="secondary">
        Alternatives the model priced for this match. These are not recommendations or guaranteed
        outcomes.
      </Text>
      {visible.length === 0 ? (
        <Text variant="body" tone="secondary">
          No additional priced markets for this match.
        </Text>
      ) : (
        visible.map((item) => (
          <View key={`${item.market}-${item.selection}`} style={styles.card}>
            <View style={styles.header}>
              <Text variant="body" style={styles.flex}>
                {item.label}
              </Text>
              <Text variant="caption" tone="secondary">
                {STATUS_LABEL[item.status] ?? item.status}
              </Text>
            </View>
            {item.quotedOdds != null && item.book ? (
              <Text variant="bodySmall" tone="secondary">
                {item.book} · {item.quotedOdds.toFixed(2)}
              </Text>
            ) : (
              <Text variant="bodySmall" tone="secondary">
                No verified bookmaker price for this selection.
              </Text>
            )}
            {item.reason ? (
              <Text variant="caption" tone="muted">
                {item.reason}
              </Text>
            ) : null}
          </View>
        ))
      )}
      {!isPro && hiddenPro ? (
        <PlanGate
          title="Pro markets"
          body="Corners, shots, saves, offsides and team totals stay in the Pro preview. Goal-line alternatives are already listed above."
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[8],
    padding: space[16],
  },
  header: {
    alignItems: 'flex-start',
    flexDirection: 'row',
    gap: space[12],
  },
  flex: {
    flex: 1,
  },
});
