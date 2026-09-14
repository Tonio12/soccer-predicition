import { Link } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { Crest } from '@/src/components/ui/Crest';
import { Text } from '@/src/components/ui/Text';
import {
  formatKickoff,
  formatTime,
  isStale,
  statusLabel,
} from '@/src/lib/datetime';
import {
  areProbabilitiesValid,
  bookmakerPriceCopy,
  displayPercents,
  modelPickCopy,
} from '@/src/lib/probabilities';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { MatchBundle } from '@/src/types/football';

import { SaveButton } from './SaveButton';

type MatchCardProps = {
  bundle: MatchBundle;
  timeZone: string;
  saved: boolean;
  onToggleSave: () => void;
};

export function MatchCard({ bundle, timeZone, saved, onToggleSave }: MatchCardProps) {
  const { match, prediction, probabilitiesInvalid, withheldReason, bookmakerOdds } = bundle;
  const percents =
    prediction && areProbabilitiesValid(prediction.probabilities)
      ? displayPercents(prediction.probabilities)
      : null;
  const pick = prediction?.predictedOutcome
    ?? (bookmakerOdds
      ? (['home', 'draw', 'away'] as const).reduce((best, key) =>
          bookmakerOdds[key] < bookmakerOdds[best] ? key : best,
        'home')
      : null);
  const pickName =
    pick === 'home' ? match.home.name : pick === 'away' ? match.away.name : pick === 'draw' ? 'Draw' : null;
  const modelLine =
    prediction && percents && !probabilitiesInvalid && pickName
      ? modelPickCopy(pickName, percents[prediction.predictedOutcome])
      : withheldReason ?? null;
  const bookLine =
    bookmakerOdds && pick && pickName ? bookmakerPriceCopy(bookmakerOdds.book, bookmakerOdds[pick]) : null;
  const summary = modelLine ?? bookLine;
  const stale = isStale(match.updatedAt);

  return (
    <View style={styles.card}>
      <View style={styles.top}>
        <Link href={`/match/${match.id}`} asChild>
          <Pressable
            accessibilityRole="link"
            accessibilityLabel={`${match.home.name} vs ${match.away.name}. ${summary ?? 'Prediction not available for this match.'}${modelLine && bookLine ? ` ${bookLine}` : ''}`}
            style={styles.link}>
            <View style={styles.meta}>
              <Text variant="caption" tone="muted">
                {match.competition.name}
              </Text>
              <Text
                variant="caption"
                tone={match.status === 'live' ? 'danger' : match.status === 'scheduled' ? 'secondary' : 'muted'}>
                {statusCopy(match, timeZone)}
              </Text>
            </View>
            {stale ? (
              <Text variant="caption" tone="warning">
                Stale data
              </Text>
            ) : null}
            <View style={styles.teams}>
              <TeamRow name={match.home.name} crestUrl={match.home.crestUrl} side="Home" />
              <Text variant="caption" tone="muted" style={styles.versus}>
                vs
              </Text>
              <TeamRow name={match.away.name} crestUrl={match.away.crestUrl} side="Away" />
            </View>
            <Text variant="bodySmall" tone="secondary">
              {match.status === 'scheduled'
                ? formatKickoff(match.kickoffUtc, timeZone)
                : match.status === 'live' || match.status === 'finished'
                  ? scoreLine(match)
                  : statusLabel(match.status)}
            </Text>
            <Text variant="body" style={styles.summary}>
              {summary ?? 'Prediction not available for this match.'}
            </Text>
            {modelLine && bookLine ? (
              <Text variant="bodySmall" tone="secondary">
                {bookLine}
              </Text>
            ) : null}
          </Pressable>
        </Link>
        <SaveButton
          saved={saved}
          homeName={match.home.name}
          awayName={match.away.name}
          onToggle={onToggleSave}
        />
      </View>
    </View>
  );
}

function TeamRow({
  name,
  crestUrl,
  side,
}: {
  name: string;
  crestUrl?: string;
  side: string;
}) {
  return (
    <View style={styles.teamRow}>
      <Crest name={name} uri={crestUrl} size={layout.crestCard} />
      <View style={styles.teamText}>
        <Text variant="caption" tone="muted">
          {side}
        </Text>
        <Text variant="h3" numberOfLines={2}>
          {name}
        </Text>
      </View>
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

function scoreLine(match: MatchBundle['match']): string {
  if (!match.score) return statusLabel(match.status);
  return `${match.score.home}–${match.score.away}`;
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    padding: space[16],
  },
  top: {
    flexDirection: 'row',
    gap: space[8],
  },
  link: {
    flex: 1,
    gap: space[12],
  },
  meta: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
    justifyContent: 'space-between',
  },
  teams: {
    gap: space[8],
  },
  teamRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  teamText: {
    flex: 1,
    minWidth: 0,
  },
  versus: {
    marginLeft: layout.crestCard + space[12],
  },
  summary: {
    marginTop: space[4],
  },
});
