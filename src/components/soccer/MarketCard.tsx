import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { formatTimestamp } from '@/src/lib/datetime';
import { color, radius, space } from '@/src/theme/tokens';
import type { MarketSelection } from '@/src/types/football';

type MarketCardProps = {
  market: MarketSelection;
  timeZone: string;
};

export function MarketCard({ market, timeZone }: MarketCardProps) {
  return (
    <View style={styles.card}>
      <Text variant="body">{market.label}</Text>
      <Text variant="bodySmall" tone="secondary">
        Fair odds {market.fairOdds.toFixed(2)}
        {market.consensusOdds != null ? ` · Consensus ${market.consensusOdds.toFixed(2)}` : ''}
      </Text>
      <Text variant="caption" tone="muted">
        Generated {formatTimestamp(market.generatedAt, timeZone)}
        {market.modelVersion ? ` · Model ${market.modelVersion}` : ''}
      </Text>
      {market.factors.slice(0, 2).map((factor) => (
        <View key={factor.label} style={styles.factor}>
          <Text variant="label">{factor.label}</Text>
          <Text variant="bodySmall" tone="secondary">
            {factor.explanation}
          </Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[8],
    padding: space[16],
  },
  factor: {
    gap: space[4],
  },
});
