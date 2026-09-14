import { StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';

import { Text } from '@/src/components/ui/Text';
import { formatTimestamp } from '@/src/lib/datetime';
import { actualOutcome, areProbabilitiesValid, outcomeLabel } from '@/src/lib/probabilities';
import { color, layout, space } from '@/src/theme/tokens';
import type { Match, Prediction } from '@/src/types/football';

type PredictionResultProps = {
  match: Match;
  prediction: Prediction | null;
  timeZone: string;
};

export function PredictionResult({ match, prediction, timeZone }: PredictionResultProps) {
  const evaluated =
    match.status === 'finished' &&
    prediction &&
    areProbabilitiesValid(prediction.probabilities) &&
    actualOutcome(match.score);
  const result = !prediction || match.status === 'postponed' || match.status === 'cancelled' || match.status === 'scheduled' || match.status === 'live'
    ? 'Not evaluated'
    : evaluated && actualOutcome(match.score) === prediction.predictedOutcome
      ? 'Correct'
      : evaluated
        ? 'Incorrect'
        : 'Not evaluated';

  const iconName = result === 'Correct' ? 'success' : result === 'Incorrect' ? 'alert' : 'minus';
  const tone = result === 'Correct' ? 'accent' : result === 'Incorrect' ? 'danger' : 'secondary';

  return (
    <View style={styles.wrap}>
      <Text variant="h3">Result vs prediction</Text>
      <View style={styles.row}>
        <Icon name={iconName} color={iconColor(result)} size={layout.iconControl} />
        <Text variant="label" tone={tone}>
          {result}
        </Text>
      </View>
      {prediction ? (
        <Text variant="bodySmall" tone="secondary">
          Pre-match pick: {outcomeLabel(prediction.predictedOutcome)}, generated{' '}
          {formatTimestamp(prediction.generatedAt, timeZone)}
          {prediction.modelVersion ? ` · Model ${prediction.modelVersion}` : ''}
        </Text>
      ) : (
        <Text variant="bodySmall" tone="secondary">
          No pre-match prediction was stored for this match.
        </Text>
      )}
    </View>
  );
}

function iconColor(result: string): string {
  if (result === 'Correct') return color.accent.primary;
  if (result === 'Incorrect') return color.status.danger;
  return color.text.muted;
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
});
