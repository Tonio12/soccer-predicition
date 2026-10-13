import { StyleSheet, View } from 'react-native';

import { GlassCard } from '@/src/components/glass/GlassCard';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Text } from '@/src/components/ui/Text';
import { space } from '@/src/theme/tokens';
import type { MarketCandidate } from '@/src/types/football';

type CandidateMarketsProps = {
  candidates: MarketCandidate[];
  isPro: boolean;
};

const VALUE_CHIP: Record<string, { label: string; tone: 'good' | 'warn' | 'neutral' }> = {
  published: { label: 'Value passes', tone: 'good' },
  priced: { label: 'Priced, not selected', tone: 'neutral' },
  withheld: { label: 'Value does not pass', tone: 'warn' },
  unpriced: { label: 'No price', tone: 'neutral' },
};

/** Corners and shots have too little stored history to be validated. */
const THIN_FAMILIES = new Set(['corners', 'shots']);

export function CandidateMarkets({ candidates, isPro }: CandidateMarketsProps) {
  const visible = candidates.filter((item) => isPro || !item.isProMarket);
  const hiddenPro = candidates.some((item) => item.isProMarket);

  return (
    <View style={styles.wrap}>
      <Text variant="h3">Other model markets</Text>
      <Text variant="bodySmall" tone="secondary">
        Alternatives the model priced for this match. These are not recommendations or guaranteed
        outcomes.
      </Text>
      {visible.length === 0 ? (
        <Text variant="body" tone="secondary">
          No additional priced markets for this match.
        </Text>
      ) : (
        visible.map((item) => (
          <GlassCard key={`${item.market}-${item.selection}`} style={styles.card}>
            <Text variant="body">{item.label}</Text>
            <View style={styles.chips}>
              <StatusChip
                label={item.validated ? 'Validated' : 'Unvalidated'}
                tone={item.validated ? 'good' : 'warn'}
              />
              <StatusChip
                label={VALUE_CHIP[item.status]?.label ?? item.status}
                tone={VALUE_CHIP[item.status]?.tone ?? 'neutral'}
              />
              {THIN_FAMILIES.has(item.family) ? (
                <StatusChip label="Not predictive: little data" tone="warn" />
              ) : null}
            </View>
            {item.quotedOdds != null && item.book ? (
              <Text variant="bodySmall" tone="secondary">
                {item.book} · {item.quotedOdds.toFixed(2)}
              </Text>
            ) : (
              <Text variant="bodySmall" tone="secondary">
                No verified bookmaker price for this selection.
              </Text>
            )}
            {item.reason ? (
              <Text variant="caption" tone="muted">
                {item.reason}
              </Text>
            ) : null}
          </GlassCard>
        ))
      )}
      {!isPro && hiddenPro ? (
        <PlanGate
          title="Pro markets"
          body="Corners, shots, saves, offsides and team totals stay in the Pro preview. Goal-line alternatives are already listed above."
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  card: {
    gap: space[8],
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
});
