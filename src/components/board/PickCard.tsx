import { useRouter } from 'expo-router';
import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { BoardPick } from '@/src/api/client';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { Text } from '@/src/components/ui/Text';
import { basisLabel, COPY } from '@/src/lib/campaignBuilder';
import { formatTime } from '@/src/lib/datetime';
import { color, fontFamily, space } from '@/src/theme/tokens';

type PickCardProps = { pick: BoardPick; timeZone: string; rank?: number };

/** Chips say what the number is: how well tested the market is, and whether the price is fair. */
export function PickChips({ pick }: { pick: Pick<BoardPick, 'tested' | 'basis' | 'good_value' | 'enough_data' | 'family'> }) {
  const basis = basisLabel({ basis: pick.basis, validated: pick.tested });
  return (
    <View style={styles.chips}>
      <StatusChip
        label={basis.label}
        tone={basis.tone}
      />
      <StatusChip
        label={pick.good_value ? COPY.valuePasses : COPY.valueFails}
        tone={pick.good_value ? 'good' : 'neutral'}
      />
      {pick.enough_data ? null : <StatusChip label="Little past data for these teams" tone="neutral" />}
    </View>
  );
}

function PickCardView({ pick, timeZone, rank }: PickCardProps) {
  const router = useRouter();
  return (
    <GlassCard padded={false} style={styles.card}>
      <Pressable
        accessibilityRole="link"
        accessibilityLabel={`${pick.label}. ${pick.pick}, odds ${pick.odds.toFixed(2)}, chance ${Math.round(pick.probability * 100)} percent. ${basisLabel({ basis: pick.basis, validated: pick.tested }).label}`}
        onPress={() => router.push(`/match/${pick.match_id}`)}
        style={styles.body}>
        <View style={styles.head}>
          {rank != null ? <Text style={styles.rank}>{rank}</Text> : null}
          <View style={styles.flex}>
            <Text variant="label" numberOfLines={2}>
              {pick.label}
            </Text>
            <Text variant="caption" tone="muted" numberOfLines={1}>
              {pick.competition} · {formatTime(pick.kickoff_utc, timeZone)}
            </Text>
          </View>
        </View>
        <View style={styles.pickRow}>
          <Text style={styles.pick} numberOfLines={2}>
            {pick.pick}
          </Text>
          <View style={styles.numbers}>
            <Text style={styles.odds}>{pick.odds.toFixed(2)}</Text>
            <Text variant="caption" tone="secondary">
              {Math.round(pick.probability * 100)}% model
            </Text>
          </View>
        </View>
        <PickChips pick={pick} />
      </Pressable>
    </GlassCard>
  );
}

export const PickCard = memo(
  PickCardView,
  (a, b) => a.pick === b.pick && a.timeZone === b.timeZone && a.rank === b.rank,
);

const styles = StyleSheet.create({
  card: { marginBottom: space[8] },
  body: { gap: space[8], padding: space[16] },
  head: { alignItems: 'center', flexDirection: 'row', gap: space[12] },
  flex: { flex: 1 },
  rank: { color: color.accent.primary, fontFamily: fontFamily.bold, fontSize: 18, minWidth: 22 },
  pickRow: { alignItems: 'center', flexDirection: 'row', gap: space[12], justifyContent: 'space-between' },
  pick: { color: color.text.primary, flex: 1, fontFamily: fontFamily.semibold, fontSize: 16, lineHeight: 22 },
  numbers: { alignItems: 'flex-end' },
  odds: { color: color.accent.primary, fontFamily: fontFamily.bold, fontSize: 22, lineHeight: 28 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space[8] },
});
