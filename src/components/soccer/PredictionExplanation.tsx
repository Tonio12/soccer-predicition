import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import type { Prediction } from '@/src/types/football';

type PredictionExplanationProps = {
  prediction: Prediction | null;
};

export function PredictionExplanation({ prediction }: PredictionExplanationProps) {
  const factors = prediction?.factors.slice(0, 4) ?? [];

  return (
    <View nativeID="explanation" style={styles.wrap}>
      <Text variant="h3">Why this prediction</Text>
      {factors.length === 0 ? (
        <Text variant="body" tone="secondary">
          Explanation inputs are unavailable for this match. The model did not supply data-backed
          factors, and none were invented.
        </Text>
      ) : (
        factors.map((factor) => (
          <View key={factor.label} style={styles.factor}>
            <Text variant="label">{factor.label}</Text>
            <Text variant="body" tone="secondary">
              {factor.explanation}
            </Text>
            {factor.source ? (
              <Text variant="caption" tone="muted">
                Source: {factor.source}
              </Text>
            ) : null}
          </View>
        ))
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  factor: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.button,
    borderWidth: 1,
    gap: space[4],
    padding: space[16],
  },
});
