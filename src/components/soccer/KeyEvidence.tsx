import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { pickTeamName } from '@/src/lib/teamNames';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { EvidenceLayers, Prediction, SampleProjection } from '@/src/types/football';

type KeyEvidenceProps = {
  prediction: Prediction | null;
  projections?: SampleProjection[];
  evidenceLayers?: EvidenceLayers | null;
  homeName: string;
  awayName: string;
};

export function expectedGoalsFromFactors(
  prediction: Prediction | null,
): { home: number; away: number } | null {
  const factor = prediction?.factors?.find((item) => item.label === 'Expected goals');
  if (!factor?.explanation) return null;
  const match = factor.explanation.match(/([\d.]+)\s+home\s*·\s*([\d.]+)\s+away/i);
  if (!match) return null;
  const home = Number(match[1]);
  const away = Number(match[2]);
  if (!Number.isFinite(home) || !Number.isFinite(away)) return null;
  return { home, away };
}

export function KeyEvidence({
  prediction,
  projections = [],
  evidenceLayers,
  homeName,
  awayName,
}: KeyEvidenceProps) {
  const projectedGoals = projections.find((item) => item.id === 'goals');
  const factorGoals = expectedGoalsFromFactors(prediction);
  const rows: Array<{ id: string; label: string; home: number; away: number }> = [];

  if (projectedGoals && Number.isFinite(projectedGoals.home) && Number.isFinite(projectedGoals.away)) {
    rows.push({
      id: 'goals',
      label: 'Goals',
      home: projectedGoals.home,
      away: projectedGoals.away,
    });
  } else if (factorGoals) {
    rows.push({
      id: 'goals',
      label: 'Goals',
      home: factorGoals.home,
      away: factorGoals.away,
    });
  }

  for (const item of projections) {
    if (item.id === 'goals') continue;
    if (!Number.isFinite(item.home) || !Number.isFinite(item.away)) continue;
    rows.push({
      id: item.id,
      label: item.label,
      home: item.home,
      away: item.away,
    });
  }

  const sample =
    projections.find((item) => (item.sampleMatches ?? 0) > 0)?.sampleMatches ?? null;
  const [open, setOpen] = useState(false);

  return (
    <View style={styles.wrap}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel="Key evidence"
        onPress={() => setOpen((value) => !value)}
        style={styles.header}>
        <View style={styles.copy}>
          <View style={styles.titleRow}>
            <Text variant="h3">Key evidence</Text>
            <Icon name="info" color={color.text.muted} size={16} />
          </View>
          <Text variant="caption" tone="secondary">
            What each team has averaged in this fixture’s recent sample. Not a matchup forecast and not a
            guarantee.
          </Text>
        </View>
        <Icon
          name={open ? 'chevronDown' : 'chevron'}
          color={color.text.muted}
          size={layout.iconControl}
        />
      </Pressable>

      {open ? (
        <View style={styles.body}>
          {evidenceLayers?.summary ? (
            <Text variant="caption" tone="muted">
              Selection stack: {evidenceLayers.summary}
            </Text>
          ) : null}
          {sample ? (
            <Text variant="caption" tone="muted">
              From {sample} team-sample appearances
            </Text>
          ) : null}

          {rows.length ? (
            <View style={styles.sections}>
              {rows.map((row) => {
                const max = Math.max(row.home, row.away, 1);
                return (
                  <View key={row.id} style={styles.section}>
                    <Text variant="bodySmall">{row.label} per match</Text>
                    <View style={styles.bars}>
                      <RateBar label={pickTeamName(homeName)} value={row.home} max={max} />
                      <RateBar label={pickTeamName(awayName)} value={row.away} max={max} />
                    </View>
                  </View>
                );
              })}
            </View>
          ) : (
            <Text variant="bodySmall" tone="secondary">
              Sample averages are not available for this fixture yet.
            </Text>
          )}

          <Text variant="caption" tone="muted">
            Team stats can differ when they use a shorter last-5 window. Market picks use layered
            evidence (family baseline, supporting stats, then H2H) — not these averages alone.
          </Text>
        </View>
      ) : null}
    </View>
  );
}

function RateBar({ label, value, max }: { label: string; value: number; max: number }) {
  const width = `${Math.max(8, Math.round((value / max) * 100))}%`;
  return (
    <View style={styles.barRow}>
      <Text variant="bodySmall" style={styles.barLabel}>
        {label}
      </Text>
      <View style={styles.track}>
        <View style={[styles.fill, { width: width as `${number}%` }]} />
      </View>
      <Text variant="label" style={styles.barValue}>
        {value.toFixed(1)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    borderTopColor: color.border.subtle,
    borderTopWidth: StyleSheet.hairlineWidth,
    gap: space[12],
    paddingTop: space[16],
  },
  header: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
    minHeight: layout.touch,
  },
  copy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  titleRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
  },
  body: {
    gap: space[8],
  },
  sections: {
    gap: space[16],
    marginTop: space[4],
  },
  section: {
    gap: space[8],
  },
  bars: {
    gap: space[12],
  },
  barRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  barLabel: {
    width: 88,
  },
  track: {
    backgroundColor: color.bg.elevated,
    borderRadius: radius.pill,
    flex: 1,
    height: 10,
    overflow: 'hidden',
  },
  fill: {
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    height: '100%',
  },
  barValue: {
    minWidth: 40,
    textAlign: 'right',
  },
});
