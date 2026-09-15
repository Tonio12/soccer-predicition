import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import type { EvidenceCoverage as Coverage, EvidenceSide } from '@/src/types/football';

const ROWS: Array<{ id: string; label: string; field?: string; h2h?: boolean }> = [
  { id: 'matches', label: 'Recent matches' },
  { id: 'goals', label: 'Goals', field: 'goals' },
  { id: 'shots', label: 'Shots', field: 'shots' },
  { id: 'shots_on_target', label: 'Shots on target', field: 'shots_on_target' },
  { id: 'corners', label: 'Corners', field: 'corners' },
  { id: 'possession', label: 'Possession', field: 'possession' },
  { id: 'xg', label: 'Expected goals', field: 'xg' },
  { id: 'yellow_cards', label: 'Yellow cards', field: 'yellow_cards' },
  { id: 'h2h', label: 'Head-to-head', h2h: true },
];

type EvidenceCoverageProps = {
  coverage?: Coverage | null;
  homeName: string;
  awayName: string;
};

export function EvidenceCoverage({ coverage, homeName, awayName }: EvidenceCoverageProps) {
  return (
    <View style={styles.wrap}>
      <Text variant="h3">Evidence coverage</Text>
      <Text variant="bodySmall" tone="secondary">
        Recent finished matches for these two teams used as inputs for this fixture. Missing fields
        stay missing; they are not filled with zeros or averages.
      </Text>
      {!coverage ? (
        <Text variant="body" tone="secondary">
          Coverage snapshot unavailable for this match.
        </Text>
      ) : (
        <View style={styles.card}>
          <View style={styles.row}>
            <Text variant="caption" tone="muted" style={styles.label} />
            <Text variant="caption" tone="muted" style={styles.value}>
              {homeName}
            </Text>
            <Text variant="caption" tone="muted" style={[styles.value, styles.right]}>
              {awayName}
            </Text>
          </View>
          {ROWS.map((row) => (
            <View key={row.id} style={styles.row}>
              <Text variant="label" style={styles.label}>
                {row.label}
              </Text>
              <CoverageValue side={coverage.home} row={row} teamName={homeName} />
              <CoverageValue side={coverage.away} row={row} teamName={awayName} align="right" />
            </View>
          ))}
          {coverage.mode ? (
            <Text variant="caption" tone="muted">
              {coverage.mode === 'fixture_sample'
                ? 'Coverage for this fixture’s recent team sample only.'
                : coverage.mode === 'observed'
                  ? 'Using originally available observations.'
                  : coverage.mode === 'reconstructed_4h_lag'
                    ? 'Research reconstruction with a four-hour lag, not prospective validation.'
                    : `Coverage mode: ${coverage.mode}.`}
            </Text>
          ) : null}
        </View>
      )}
    </View>
  );
}

function CoverageValue({
  side,
  row,
  teamName,
  align,
}: {
  side: EvidenceSide;
  row: (typeof ROWS)[number];
  teamName: string;
  align?: 'right';
}) {
  const sample = side.matches ?? 0;
  let text = '—';
  if (row.h2h) {
    text = sample > 0 || (side.h2hMatches ?? 0) > 0 ? String(side.h2hMatches ?? 0) : '—';
  } else if (!row.field) {
    text = sample > 0 ? String(sample) : '—';
  } else if (sample > 0) {
    const count = side.fields?.[row.field];
    text = count == null ? '—' : `${count} of ${sample}`;
  }
  const missing = text === '—';
  return (
    <Text
      variant="bodySmall"
      tone={missing ? 'muted' : 'primary'}
      style={[styles.value, align === 'right' && styles.right]}
      accessibilityLabel={
        missing ? `${teamName} ${row.label} unavailable` : `${teamName} ${row.label} ${text}`
      }>
      {text}
    </Text>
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
    gap: space[12],
    padding: space[16],
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  label: {
    flex: 1.4,
  },
  value: {
    flex: 1,
  },
  right: {
    textAlign: 'right',
  },
});
