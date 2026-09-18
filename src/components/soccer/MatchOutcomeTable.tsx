import { StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { areProbabilitiesValid, displayPercents } from '@/src/lib/probabilities';
import { pickTeamName } from '@/src/lib/teamNames';
import { color, space } from '@/src/theme/tokens';
import type { BookmakerOdds, Outcome, Prediction } from '@/src/types/football';

const ORDER: Outcome[] = ['home', 'draw', 'away'];

type MatchOutcomeTableProps = {
  prediction: Prediction | null;
  homeName: string;
  awayName: string;
  invalid?: boolean;
  withheldReason?: string | null;
  bookmakerOdds?: BookmakerOdds | null;
};

function outcomeName(outcome: Outcome, homeName: string, awayName: string): string {
  if (outcome === 'draw') return 'Draw';
  return `${pickTeamName(outcome === 'home' ? homeName : awayName)} win`;
}

export function MatchOutcomeTable({
  prediction,
  homeName,
  awayName,
  invalid,
  withheldReason,
  bookmakerOdds,
}: MatchOutcomeTableProps) {
  if (!prediction || invalid || !areProbabilitiesValid(prediction.probabilities)) {
    return (
      <View style={styles.wrap}>
        <Text variant="h3">Match outcome</Text>
        <Text variant="bodySmall" tone="secondary">
          {withheldReason ?? 'Prediction not available for this match.'}
        </Text>
      </View>
    );
  }

  const percents = displayPercents(prediction.probabilities);
  const book = bookmakerOdds?.book;

  return (
    <View style={styles.wrap}>
      <View style={styles.header}>
        <Text variant="h3">Match outcome</Text>
        <View style={styles.meta}>
          <Text variant="caption" tone="muted">
            Model estimates{book ? ` · ${book} odds` : ''}
          </Text>
          <Icon name="info" color={color.text.muted} size={16} />
        </View>
      </View>
      <View style={styles.grid}>
        {ORDER.map((outcome) => (
          <View key={outcome} style={styles.cell}>
            <Text variant="caption" tone="secondary" style={styles.center} numberOfLines={2}>
              {outcomeName(outcome, homeName, awayName)}
            </Text>
            <Text variant="h3" style={styles.center}>
              {percents[outcome]}%
            </Text>
            <Text variant="caption" tone="muted" style={styles.center}>
              {bookmakerOdds ? bookmakerOdds[outcome].toFixed(2) : '—'}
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
  header: {
    gap: space[4],
  },
  meta: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
  },
  grid: {
    flexDirection: 'row',
    gap: space[8],
  },
  cell: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  center: {
    textAlign: 'center',
  },
});
