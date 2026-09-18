import { Link } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import type { StakeDouble } from '@/src/types/football';

type ModelBoardProps = {
  stakeDouble?: StakeDouble | null;
};

export function ModelBoard({ stakeDouble }: ModelBoardProps) {
  if (!stakeDouble || stakeDouble.legs.length === 0) {
    return (
      <View style={styles.card}>
        <Text variant="h2">Today’s 2.00 selections</Text>
        <Text variant="body" tone="secondary">
          Waiting for bookmaker prices so the model can pick one market per match whose combined
          odds sit near 2.00. Prices come from Bet365 (1xBet fallback). When the same selections
          can be matched on SportyBet, a booking code is shown on the campaign. This is not a bet we take.
        </Text>
      </View>
    );
  }

  const target = stakeDouble.targetOdds || 2;

  return (
    <View style={styles.card}>
      <Text variant="h2">Today’s 2.00 selections</Text>
      <Text variant="bodySmall" tone="secondary">
        Combined {stakeDouble.book} odds {stakeDouble.combinedOdds.toFixed(2)} · target {target.toFixed(2)}.
        Each leg is the model’s best market on that match from past league stats and the book
        price. Mix can be 1X2, BTTS, goals, or corners. Not a guarantee.
      </Text>
      {stakeDouble.legs.map((leg) => (
        <View key={`${leg.matchId}-${leg.label}`} style={styles.row}>
          <Link href={`/match/${leg.matchId}`} accessibilityRole="link">
            <Text variant="body">{leg.label}</Text>
          </Link>
          <Text variant="bodySmall" tone="secondary">
            {legCopy(leg.book, leg.odds, leg.modelP)}
          </Text>
        </View>
      ))}
    </View>
  );
}

function legCopy(book: string, odds: number, modelP?: number | null): string {
  const price = `${book} ${odds.toFixed(2)}`;
  if (modelP == null || !Number.isFinite(modelP)) {
    return price;
  }
  return `${price} · ${Math.round(modelP * 100)}% model probability`;
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[12],
    marginBottom: space[32],
    padding: space[16],
  },
  row: {
    borderColor: color.border.subtle,
    borderTopWidth: 1,
    gap: space[4],
    paddingTop: space[12],
  },
});
