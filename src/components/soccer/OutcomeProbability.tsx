import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { areProbabilitiesValid, displayPercents, outcomeLabel } from '@/src/lib/probabilities';
import { color, radius, space } from '@/src/theme/tokens';
import type { BookmakerOdds, Outcome, Prediction } from '@/src/types/football';

const ORDER: Outcome[] = ['home', 'draw', 'away'];
const CHART = {
  home: color.chart.home,
  draw: color.chart.draw,
  away: color.chart.away,
} as const;

type OutcomeProbabilityProps = {
  prediction: Prediction | null;
  invalid?: boolean;
  withheldReason?: string | null;
  bookmakerOdds?: BookmakerOdds | null;
};

export function OutcomeProbability({
  prediction,
  invalid,
  withheldReason,
  bookmakerOdds,
}: OutcomeProbabilityProps) {
  if (!prediction || invalid || !areProbabilitiesValid(prediction.probabilities)) {
    return (
      <View style={styles.wrap}>
        <Text variant="h3">Outcome probabilities</Text>
        <Text variant="body" tone="secondary">
          {withheldReason ?? 'Prediction not available for this match.'}
        </Text>
      </View>
    );
  }

  const percents = displayPercents(prediction.probabilities);
  const summary = ORDER.map(
    (outcome) => `${outcomeLabel(outcome)} ${percents[outcome]} percent`,
  ).join(', ');

  return (
    <View accessibilityLabel={`Model probabilities: ${summary}`} style={styles.wrap}>
      <Text variant="h3">Outcome probabilities</Text>
      <View style={styles.bar}>
        {ORDER.map((outcome) => {
          const width = percents[outcome];
          if (width <= 0) return null;
          return (
            <View
              key={outcome}
              style={[styles.segment, { flexGrow: width, backgroundColor: CHART[outcome] }]}
            />
          );
        })}
      </View>
      <View style={styles.legend}>
        {ORDER.map((outcome) => (
          <View key={outcome} style={styles.legendItem}>
            <View style={[styles.swatch, { backgroundColor: CHART[outcome] }]} />
            <Text variant="bodySmall">
              {outcomeLabel(outcome)} · {percents[outcome]}% model
              {bookmakerOdds
                ? ` · ${bookmakerOdds.book} ${bookmakerOdds[outcome].toFixed(2)}`
                : ''}
            </Text>
          </View>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  bar: {
    borderRadius: radius.input,
    flexDirection: 'row',
    height: 16,
    overflow: 'hidden',
  },
  segment: {
    minWidth: 2,
  },
  legend: {
    gap: space[8],
  },
  legendItem: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  swatch: {
    borderRadius: radius.pill,
    height: 10,
    width: 10,
  },
});
