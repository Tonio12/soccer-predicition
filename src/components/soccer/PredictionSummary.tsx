import { Link } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { chanceWord } from '@/src/lib/campaignBuilder';
import { formatTimestamp } from '@/src/lib/datetime';
import {
  areProbabilitiesValid,
  displayPercents,
  outcomeLabel,
} from '@/src/lib/probabilities';
import { space } from '@/src/theme/tokens';
import type { BookmakerOdds, HeadlinePick, Prediction } from '@/src/types/football';

type PredictionSummaryProps = {
  prediction: Prediction | null;
  headlinePick?: HeadlinePick | null;
  invalid?: boolean;
  withheldReason?: string | null;
  timeZone: string;
  matchId: string;
  bookmakerOdds?: BookmakerOdds | null;
};

export function PredictionSummary({
  prediction,
  headlinePick,
  invalid,
  withheldReason,
  timeZone,
  matchId,
  bookmakerOdds,
}: PredictionSummaryProps) {
  if (headlinePick && Number.isFinite(headlinePick.probability)) {
    const percent = Math.min(99, Math.max(1, Math.round(headlinePick.probability * 100)));
    const line = /% (model probability|implied by)/.test(headlinePick.label)
      ? headlinePick.label
      : `${headlinePick.label} · ${percent}% ${chanceWord(headlinePick.basis)}`;
    return (
      <View style={styles.wrap}>
        <Text variant="h3">Headline pick</Text>
        <Text variant="body">{line}</Text>
        {headlinePick.book && headlinePick.quotedOdds != null ? (
          <Text variant="body">
            {headlinePick.book} · {headlinePick.quotedOdds.toFixed(2)}
          </Text>
        ) : bookmakerOdds ? (
          <Text variant="body">
            {bookmakerOdds.book} {bookmakerOdds.home.toFixed(2)} / {bookmakerOdds.draw.toFixed(2)} /{' '}
            {bookmakerOdds.away.toFixed(2)} (home / draw / away)
          </Text>
        ) : (
          <Text variant="bodySmall" tone="secondary">
            Bookmaker prices are not in yet for this match.
          </Text>
        )}
        <Text variant="bodySmall" tone="secondary">
          Highest probability among priced markets for this fixture. Not a guarantee.
        </Text>
        {prediction ? (
          <Text variant="bodySmall" tone="secondary">
            Generated {formatTimestamp(prediction.generatedAt, timeZone)}
            {prediction.modelVersion ? ` · Model ${prediction.modelVersion}` : ''}
          </Text>
        ) : null}
        <Link href={`/match/${matchId}#explanation`} accessibilityRole="link">
          <Text variant="label" tone="accent">
            Read the explanation
          </Text>
        </Link>
      </View>
    );
  }

  if (!prediction || invalid || !areProbabilitiesValid(prediction.probabilities)) {
    return (
      <View style={styles.wrap}>
        <Text variant="h3">Prediction</Text>
        <Text variant="body" tone="secondary">
          {withheldReason ?? 'Prediction not available for this match.'}
        </Text>
      </View>
    );
  }

  const percents = displayPercents(prediction.probabilities);

  return (
    <View style={styles.wrap}>
      <Text variant="h3">Prediction</Text>
      <Text variant="body">
        {outcomeLabel(prediction.predictedOutcome)} · {percents[prediction.predictedOutcome]}% model
        probability
      </Text>
      {bookmakerOdds ? (
        <Text variant="body">
          {bookmakerOdds.book} {bookmakerOdds.home.toFixed(2)} / {bookmakerOdds.draw.toFixed(2)} /{' '}
          {bookmakerOdds.away.toFixed(2)} (home / draw / away)
        </Text>
      ) : (
        <Text variant="bodySmall" tone="secondary">
          Bookmaker prices are not in yet for this match.
        </Text>
      )}
      <Text variant="bodySmall" tone="secondary">
        The percentage is this app’s Poisson model from finished scores. The decimal prices are
        bookmaker odds. They are different numbers. Neither is a guarantee.
      </Text>
      <Text variant="bodySmall" tone="secondary">
        Generated {formatTimestamp(prediction.generatedAt, timeZone)}
        {prediction.modelVersion ? ` · Model ${prediction.modelVersion}` : ''}
      </Text>
      {prediction.reliability ? (
        <View style={styles.reliability}>
          <Text variant="label">{prediction.reliability.label}</Text>
          <Text variant="bodySmall" tone="secondary">
            {prediction.reliability.definition}
          </Text>
        </View>
      ) : null}
      <Link href={`/match/${matchId}#explanation`} accessibilityRole="link">
        <Text variant="label" tone="accent">
          Read the explanation
        </Text>
      </Link>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  reliability: {
    gap: space[4],
  },
});
