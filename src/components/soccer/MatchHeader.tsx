import { ImageBackground, StyleSheet, View } from 'react-native';

import { Crest } from '@/src/components/ui/Crest';
import { Text } from '@/src/components/ui/Text';
import { formatKickoffDetail, statusLabel } from '@/src/lib/datetime';
import { pickTeamName } from '@/src/lib/teamNames';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { Match } from '@/src/types/football';

type MatchHeaderProps = {
  match: Match;
  timeZone: string;
};

export function MatchHeader({ match, timeZone }: MatchHeaderProps) {
  const live =
    match.status === 'live'
      ? match.minute != null
        ? `Live · ${match.minute}′`
        : 'Live'
      : null;
  const centre =
    match.score != null
      ? `${match.score.home}–${match.score.away}`
      : live ?? 'VS';

  return (
    <ImageBackground
      source={require('../../../assets/images/matchday-journal-stadium.png')}
      style={styles.hero}
      imageStyle={styles.image}
      accessibilityLabel={`${match.home.name} vs ${match.away.name}. ${match.competition.name}. ${live ?? formatKickoffDetail(match.kickoffUtc, timeZone)}`}>
      <View style={styles.dim} />
      <Text variant="caption" style={styles.meta}>
        {match.competition.name} · {live ?? formatKickoffDetail(match.kickoffUtc, timeZone)}
        {match.status !== 'live' && match.status !== 'scheduled' ? ` · ${statusLabel(match.status)}` : ''}
      </Text>
      <View style={styles.teams}>
        <View style={styles.team}>
          <Crest name={match.home.name} uri={match.home.crestUrl} size={layout.crestHeader} />
          <Text variant="label" style={styles.teamName} numberOfLines={2}>
            {pickTeamName(match.home.name)}
          </Text>
        </View>
        <Text variant="label" style={styles.vs}>
          {centre}
        </Text>
        <View style={styles.team}>
          <Crest name={match.away.name} uri={match.away.crestUrl} size={layout.crestHeader} />
          <Text variant="label" style={styles.teamName} numberOfLines={2}>
            {pickTeamName(match.away.name)}
          </Text>
        </View>
      </View>
    </ImageBackground>
  );
}

const styles = StyleSheet.create({
  hero: {
    borderRadius: radius.card,
    gap: space[16],
    overflow: 'hidden',
    paddingHorizontal: space[16],
    paddingVertical: space[20],
  },
  image: {
    borderRadius: radius.card,
  },
  dim: {
    ...StyleSheet.absoluteFill,
    backgroundColor: color.text.primary,
    opacity: 0.42,
  },
  meta: {
    color: color.accent.onPrimary,
    textAlign: 'center',
  },
  teams: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  team: {
    alignItems: 'center',
    flex: 1,
    gap: space[8],
    minWidth: 0,
  },
  teamName: {
    color: color.accent.onPrimary,
    textAlign: 'center',
  },
  vs: {
    color: color.accent.onPrimary,
  },
});
