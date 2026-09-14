import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { space } from '@/src/theme/tokens';
import type { StatRow } from '@/src/types/football';

type StatComparisonProps = {
  homeName: string;
  awayName: string;
  rows: StatRow[];
};

export function StatComparison({ homeName, awayName, rows }: StatComparisonProps) {
  return (
    <View style={styles.wrap}>
      <Text variant="h3">Supporting statistics</Text>
      {rows.length === 0 ? (
        <Text variant="body" tone="secondary">
          Supporting statistics are unavailable for this match.
        </Text>
      ) : (
        rows.map((row) => (
          <View key={row.id} style={styles.row}>
            <StatValue value={row.home} label={`${homeName} ${row.label}`} />
            <View style={styles.center}>
              <Text variant="label">{row.label}</Text>
              <Text variant="caption" tone="muted">
                {row.period}
                {row.unit ? ` · ${row.unit}` : ''}
              </Text>
            </View>
            <StatValue value={row.away} label={`${awayName} ${row.label}`} align="right" />
          </View>
        ))
      )}
    </View>
  );
}

function StatValue({
  value,
  label,
  align,
}: {
  value?: number | string | null;
  label: string;
  align?: 'right';
}) {
  const missing = value === undefined || value === null || value === '';
  return (
    <View style={[styles.value, align === 'right' && styles.right]} accessibilityLabel={missing ? `${label} unavailable` : `${label} ${value}`}>
      <Text variant="h3" style={align === 'right' ? styles.rightText : undefined}>
        {missing ? '—' : String(value)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[16],
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  center: {
    alignItems: 'center',
    flex: 1.4,
  },
  value: {
    flex: 1,
    minWidth: 0,
  },
  right: {
    alignItems: 'flex-end',
  },
  rightText: {
    textAlign: 'right',
  },
});
