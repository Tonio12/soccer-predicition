import { StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { areProbabilitiesValid, displayPercents } from '@/src/lib/probabilities';
import { pickTeamName } from '@/src/lib/teamNames';
import { color, radius, space } from '@/src/theme/tokens';
import type { BookmakerOdds, Outcome, Prediction } from '@/src/types/football';

const ORDER: Outcome[] = ['home', 'draw', 'away'];
const DOT = {
  home: color.chart.home,
  draw: color.chart.draw,
  away: color.chart.away,
} as const;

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
        <Text variant="body" tone="secondary">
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
      <View style={styles.table}>
        <View style={[styles.row, styles.headRow]}>
          <Text variant="caption" tone="muted" style={styles.colOutcome}>
            Outcome
          </Text>
          <Text variant="caption" tone="muted" style={styles.colModel}>
            Model
          </Text>
          <Text variant="caption" tone="muted" style={styles.colOdds}>
            Odds{book ? ` (${book})` : ''}
          </Text>
        </View>
        {ORDER.map((outcome) => (
          <View key={outcome} style={styles.row}>
            <View style={styles.outcomeCell}>
              <View style={[styles.dot, { backgroundColor: DOT[outcome] }]} />
              <Text variant="body" style={styles.colOutcome}>
                {outcomeName(outcome, homeName, awayName)}
              </Text>
            </View>
            <Text variant="body" style={styles.colModel}>
              {percents[outcome]}%
            </Text>
            <Text variant="body" style={styles.colOdds}>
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
  table: {
    gap: space[12],
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  headRow: {
    paddingBottom: space[4],
  },
  outcomeCell: {
    alignItems: 'center',
    flex: 1.4,
    flexDirection: 'row',
    gap: space[8],
    minWidth: 0,
  },
  colOutcome: {
    flexShrink: 1,
  },
  colModel: {
    minWidth: 48,
    textAlign: 'right',
    width: 56,
  },
  colOdds: {
    minWidth: 72,
    textAlign: 'right',
    width: 88,
  },
  dot: {
    borderRadius: radius.pill,
    height: 8,
    width: 8,
  },
});
