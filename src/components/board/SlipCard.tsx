import { useRouter } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import type { BoardSlip } from '@/src/api/client';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { Button } from '@/src/components/ui/Button';
import { Text } from '@/src/components/ui/Text';
import { basisLabel, COPY } from '@/src/lib/campaignBuilder';
import { color, fontFamily, space } from '@/src/theme/tokens';

/** A ready-made slip: closest achievable combination to a target, every leg visible. */
export function SlipCard({ slip }: { slip: BoardSlip }) {
  const router = useRouter();
  const legs = slip.legs ?? [];
  return (
    <GlassCard strong style={styles.card}>
      <View style={styles.head}>
        <View style={styles.flex}>
          <Text variant="caption" tone="muted" style={styles.eyebrow}>
            {slip.name.toUpperCase()} · TARGET {slip.targetOdds.toFixed(2)}
          </Text>
          {slip.combinedOdds ? (
            <Text style={styles.total}>{slip.combinedOdds.toFixed(2)}</Text>
          ) : (
            <Text variant="h3">No combination yet</Text>
          )}
        </View>
        {slip.jointProbability != null ? (
          <View style={styles.chance}>
            <Text style={styles.chanceValue}>{Math.round(slip.jointProbability * 100)}%</Text>
            <Text variant="caption" tone="secondary">
              all legs win (est.)
            </Text>
          </View>
        ) : null}
      </View>
      {legs.map((leg) => (
        <View key={`${leg.match_id}-${leg.market}-${leg.selection}`} style={styles.leg}>
          <Text variant="bodySmall" numberOfLines={2}>
            {leg.label}
          </Text>
          <View style={styles.legRow}>
            <Text variant="caption" tone="secondary" style={styles.flex} numberOfLines={1}>
              {leg.pick} · {basisLabel({ basis: leg.basis, validated: leg.tested }).label}
            </Text>
            <Text variant="label" tone="accent">
              {leg.odds.toFixed(2)}
            </Text>
          </View>
        </View>
      ))}
      {slip.includesEarlyEstimates ? (
        <StatusChip label={`Includes early estimates: ${COPY.earlyHint}`} tone="warn" />
      ) : null}
      {slip.reason ? (
        <Text variant="caption" tone="muted">
          {slip.reason}
        </Text>
      ) : null}
      <Button
        label="Build a campaign from this"
        variant="secondary"
        onPress={() =>
          router.push({
            pathname: '/(tabs)/campaigns',
            params: { target: (slip.combinedOdds ?? slip.targetOdds).toFixed(2) },
          })
        }
      />
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  card: { gap: space[8] },
  head: { alignItems: 'center', flexDirection: 'row', gap: space[12] },
  flex: { flex: 1 },
  eyebrow: { letterSpacing: 1.2 },
  total: { color: color.accent.primary, fontFamily: fontFamily.bold, fontSize: 34, lineHeight: 40 },
  chance: { alignItems: 'flex-end' },
  chanceValue: { color: color.text.primary, fontFamily: fontFamily.bold, fontSize: 22 },
  leg: { borderLeftColor: color.accent.primary, borderLeftWidth: 2, gap: space[4], paddingLeft: space[12] },
  legRow: { alignItems: 'center', flexDirection: 'row', gap: space[8] },
});
