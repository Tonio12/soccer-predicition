import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { Crest } from '@/src/components/ui/Crest';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { formatTime, isStale, statusLabel } from '@/src/lib/datetime';
import {
  areProbabilitiesValid,
  bookmakerPriceCopy,
  displayPercents,
  pickLine,
} from '@/src/lib/probabilities';
import { displayTeamName } from '@/src/lib/teamNames';
import { color, layout, space } from '@/src/theme/tokens';
import type { MatchBundle } from '@/src/types/football';

import { SaveButton } from './SaveButton';

type MatchCardProps = {
  bundle: MatchBundle;
  timeZone: string;
  saved: boolean;
  onToggleSave: () => void;
};

export function MatchCard({ bundle, timeZone, saved, onToggleSave }: MatchCardProps) {
  const router = useRouter();
  const { match, prediction, probabilitiesInvalid, withheldReason, bookmakerOdds, headlinePick } =
    bundle;
  const percents =
    prediction && areProbabilitiesValid(prediction.probabilities)
      ? displayPercents(prediction.probabilities)
      : null;
  const headlinePercent =
    headlinePick && Number.isFinite(headlinePick.probability)
      ? Math.min(99, Math.max(1, Math.round(headlinePick.probability * 100)))
      : null;
  const modelLine = headlinePick
    ? headlinePercent != null && !headlinePick.label.includes('% model probability')
      ? `${headlinePick.label} · ${headlinePercent}% model probability`
      : headlinePick.label
    : prediction && percents && !probabilitiesInvalid && prediction.predictedOutcome
      ? pickLine({
          pick: prediction.predictedOutcome,
          homeName: match.home.name,
          awayName: match.away.name,
          percent: percents[prediction.predictedOutcome],
          finished: match.status === 'finished',
        })
      : withheldReason ?? null;
  const bookLine =
    headlinePick?.book && headlinePick.quotedOdds != null
      ? bookmakerPriceCopy(headlinePick.book, headlinePick.quotedOdds)
      : bookmakerOdds && prediction?.predictedOutcome
        ? bookmakerPriceCopy(
            bookmakerOdds.book,
            prediction.predictedOutcome === 'draw'
              ? bookmakerOdds.draw
              : bookmakerOdds[prediction.predictedOutcome],
          )
        : null;
  const summary = modelLine ?? bookLine;
  const stale = isStale(match.updatedAt);
  const finished = match.status === 'finished';
  const live = match.status === 'live';
  const label = `${match.home.name} vs ${match.away.name}. ${statusCopy(match, timeZone)}. ${summary ?? 'Prediction not available for this match.'}${modelLine && bookLine ? ` ${bookLine}` : ''}`;

  return (
    <View style={styles.card}>
      <View style={styles.top}>
        <Pressable
          accessibilityRole="link"
          accessibilityLabel={label}
          onPress={() => router.push(`/match/${match.id}`)}
          style={styles.fixture}>
          <View style={styles.crests}>
            <Crest name={match.home.name} uri={match.home.crestUrl} size={layout.crestCard} />
            <Crest name={match.away.name} uri={match.away.crestUrl} size={layout.crestCard} />
          </View>
          <View style={styles.names}>
            <Text variant="label" numberOfLines={2}>
              {displayTeamName(match.home.name)}
            </Text>
            <Text variant="label" numberOfLines={2}>
              {displayTeamName(match.away.name)}
            </Text>
          </View>
          <View style={styles.result}>
            {finished && match.score ? (
              <>
                <Text variant="h2" style={styles.score}>
                  {match.score.home}
                </Text>
                <View style={styles.awayScore}>
                  <Text variant="caption" tone="muted">
                    FT
                  </Text>
                  <Text variant="h2" style={styles.score}>
                    {match.score.away}
                  </Text>
                </View>
              </>
            ) : live && match.score ? (
              <>
                <Text variant="h2" style={styles.score} tone="danger">
                  {match.score.home}
                </Text>
                <View style={styles.awayScore}>
                  <Text variant="caption" tone="danger">
                    {match.minute != null ? `${match.minute}′` : 'Live'}
                  </Text>
                  <Text variant="h2" style={styles.score} tone="danger">
                    {match.score.away}
                  </Text>
                </View>
              </>
            ) : (
              <Text variant="caption" tone={match.status === 'scheduled' ? 'secondary' : 'muted'}>
                {statusCopy(match, timeZone)}
              </Text>
            )}
          </View>
        </Pressable>
        <SaveButton
          saved={saved}
          homeName={match.home.name}
          awayName={match.away.name}
          onToggle={onToggleSave}
        />
      </View>
      <Pressable
        accessibilityRole="link"
        accessibilityLabel={label}
        onPress={() => router.push(`/match/${match.id}`)}
        style={styles.prediction}>
        <Text variant="caption" tone="secondary" style={styles.summary} numberOfLines={2}>
          {stale ? 'Stale data · ' : ''}
          {summary ?? 'Prediction not available for this match.'}
        </Text>
        <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
      </Pressable>
    </View>
  );
}

function statusCopy(match: MatchBundle['match'], timeZone: string): string {
  if (match.status === 'live') {
    return match.minute != null ? `Live · ${match.minute}′` : 'Live';
  }
  if (match.status === 'scheduled') {
    return formatTime(match.kickoffUtc, timeZone);
  }
  return statusLabel(match.status);
}

const styles = StyleSheet.create({
  card: {
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: space[8],
    paddingVertical: space[12],
  },
  top: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
  },
  fixture: {
    alignItems: 'center',
    flex: 1,
    flexDirection: 'row',
    gap: space[12],
    minWidth: 0,
  },
  crests: {
    gap: space[8],
  },
  names: {
    flex: 1,
    gap: space[8],
    justifyContent: 'center',
    minWidth: 0,
  },
  result: {
    alignItems: 'flex-end',
    gap: space[8],
    justifyContent: 'center',
    minWidth: space[40],
  },
  awayScore: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  score: {
    fontVariant: ['tabular-nums'],
    minWidth: space[24],
    textAlign: 'right',
  },
  prediction: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingLeft: layout.crestCard + space[12],
  },
  summary: {
    flex: 1,
  },
});
