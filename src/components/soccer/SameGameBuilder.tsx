import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import type { SameGameBuilder as SameGameBuilderType } from '@/src/types/football';

type SameGameBuilderProps = {
  builder: SameGameBuilderType;
};

export function SameGameBuilder({ builder }: SameGameBuilderProps) {
  const title = builder.label.split(' · ')[0]?.trim() || builder.label;
  const percent = Number.isFinite(builder.probability)
    ? Math.min(99, Math.max(1, Math.round(builder.probability * 100)))
    : null;

  return (
    <View style={styles.wrap}>
      <Text variant="caption" tone="muted">
        Same-match builder
      </Text>
      <Text variant="h3" tone="accent">
        {title}
      </Text>
      <Text variant="bodySmall" tone="secondary">
        {builder.note}
      </Text>
      {builder.legs.map((leg) => (
        <Text key={`${leg.market}-${leg.selection}`} variant="bodySmall">
          {leg.label}
          {Number.isFinite(leg.quotedOdds) ? ` · ${leg.quotedOdds.toFixed(2)}` : ''}
        </Text>
      ))}
      <View style={styles.metrics}>
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            Combined model probability
          </Text>
          <Text variant="h3" tone="accent">
            {percent != null ? `${percent}%` : '—'}
          </Text>
        </View>
        <View style={styles.divider} />
        <View style={styles.metric}>
          <Text variant="caption" tone="muted">
            {builder.book} combined odds
          </Text>
          <Text variant="h3" tone="accent">
            {builder.quotedOdds.toFixed(2)}
          </Text>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[8],
    padding: space[16],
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
