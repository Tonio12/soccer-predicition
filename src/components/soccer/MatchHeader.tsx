import { StyleSheet, View } from 'react-native';

import { Crest } from '@/src/components/ui/Crest';
import { Text } from '@/src/components/ui/Text';
import { formatKickoff, statusLabel } from '@/src/lib/datetime';
import { color, layout, space } from '@/src/theme/tokens';
import type { Match } from '@/src/types/football';

type MatchHeaderProps = {
  match: Match;
  timeZone: string;
};

export function MatchHeader({ match, timeZone }: MatchHeaderProps) {
  const scoreOrKickoff =
    match.score != null
      ? `${match.score.home}–${match.score.away}`
      : match.status === 'scheduled'
        ? formatKickoff(match.kickoffUtc, timeZone)
        : statusLabel(match.status);

  return (
    <View style={styles.wrap}>
      <Text variant="caption" tone="muted">
        {match.competition.name}
      </Text>
      <Text variant="bodySmall" tone="secondary">
        {formatKickoff(match.kickoffUtc, timeZone)}
        {match.venue ? ` · ${match.venue}` : ''}
      </Text>
      <View style={styles.teams}>
        <View style={styles.team}>
          <Crest name={match.home.name} uri={match.home.crestUrl} size={layout.crestHeader} />
          <Text variant="h2">{match.home.name}</Text>
          <Text variant="caption" tone="muted">
            Home
          </Text>
        </View>
        <Text variant="score" style={styles.score}>
          {match.score ? `${match.score.home}–${match.score.away}` : 'v'}
        </Text>
        <View style={[styles.team, styles.away]}>
          <Crest name={match.away.name} uri={match.away.crestUrl} size={layout.crestHeader} />
          <Text variant="h2">{match.away.name}</Text>
          <Text variant="caption" tone="muted">
            Away
          </Text>
        </View>
      </View>
      <Text variant="label" tone={match.status === 'live' ? 'danger' : 'secondary'}>
        {match.status === 'live' && match.minute != null
          ? `Live · ${match.minute}′`
          : scoreOrKickoff}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  teams: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
    marginTop: space[8],
  },
  team: {
    flex: 1,
    gap: space[8],
    minWidth: 0,
  },
  away: {
    alignItems: 'flex-end',
  },
  score: {
    color: color.text.primary,
  },
});
