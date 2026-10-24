import { useRouter } from 'expo-router';
import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { GlassCard } from '@/src/components/glass/GlassCard';
import { basisLabel, isBookmakerBacked } from '@/src/lib/campaignBuilder';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { TeamBadge } from '@/src/components/glass/TeamBadge';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { formatTime, formatWeekdayShort, isStale, statusLabel } from '@/src/lib/datetime';
import {
  areProbabilitiesValid,
  bookmakerPriceCopy,
  displayPercents,
  pickLine,
} from '@/src/lib/probabilities';
import { color, fontFamily, glass, layout, radius, space } from '@/src/theme/tokens';
import type { MatchBundle } from '@/src/types/football';

import { SaveButton } from './SaveButton';

type MatchCardProps = {
  bundle: MatchBundle;
  timeZone: string;
  saved: boolean;
  onToggleSave: () => void;
};

function MatchCardView({ bundle, timeZone, saved, onToggleSave }: MatchCardProps) {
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
    ? headlinePercent != null && !/% (model probability|implied by)/.test(headlinePick.label)
      ? `${headlinePick.label} · ${headlinePercent}% ${isBookmakerBacked(headlinePick) ? 'implied by the bookmaker price' : 'model probability'}`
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

  const centre =
    (finished || live) && match.score ? (
      <Text style={[styles.score, live && styles.liveScore]}>
        {match.score.home} - {match.score.away}
      </Text>
    ) : (
      <Text style={styles.vs}>Vs</Text>
    );
  const tab =
    match.status === 'scheduled'
      ? `${formatWeekdayShort(match.kickoffUtc, timeZone)} / ${formatTime(match.kickoffUtc, timeZone)}`
      : statusCopy(match, timeZone);

  return (
    <GlassCard padded={false} style={styles.card}>
      <View style={styles.tabRow}>
        <View style={[styles.tab, live && styles.tabLive]}>
          <Text style={[styles.tabText, live && styles.tabTextLive]} numberOfLines={1}>
            {tab}
          </Text>
        </View>
        <View style={styles.save}>
          <SaveButton
            saved={saved}
            homeName={match.home.name}
            awayName={match.away.name}
            onToggle={onToggleSave}
          />
        </View>
      </View>
      <Pressable
        accessibilityRole="link"
        accessibilityLabel={label}
        onPress={() => router.push(`/match/${match.id}`)}
        style={styles.teams}>
        <TeamBadge name={match.home.name} uri={match.home.crestUrl} />
        <View style={styles.centre}>{centre}</View>
        <TeamBadge name={match.away.name} uri={match.away.crestUrl} />
      </Pressable>
      <View style={styles.divider} />
      <Pressable
        accessibilityRole="link"
        accessibilityLabel={label}
        onPress={() => router.push(`/match/${match.id}`)}
        style={styles.prediction}>
        <Icon name="pitch" color={color.accent.primary} size={layout.iconControl} />
        <View style={styles.summary}>
          <Text variant="caption" tone="secondary" numberOfLines={2}>
            {stale ? 'Stale data · ' : ''}
            {summary ?? 'Prediction not available for this match.'}
          </Text>
          {headlinePick ? (
            <StatusChip
              label={basisLabel(headlinePick).label}
              tone={basisLabel(headlinePick).tone}
            />
          ) : null}
        </View>
        <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
      </Pressable>
    </GlassCard>
  );
}

/** Re-render only when the match data, zone or saved flag changes, not on every parent render. */
export const MatchCard = memo(
  MatchCardView,
  (a, b) => a.bundle === b.bundle && a.timeZone === b.timeZone && a.saved === b.saved,
);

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
  card: { marginBottom: space[12] },
  tabRow: { alignItems: 'flex-start', flexDirection: 'row', justifyContent: 'center' },
  tab: {
    backgroundColor: glass.fillStrong,
    borderBottomLeftRadius: radius.card,
    borderBottomRightRadius: radius.card,
    paddingHorizontal: space[20],
    paddingVertical: space[4],
  },
  tabLive: { backgroundColor: color.accent.primary },
  tabText: { color: color.text.secondary, fontFamily: fontFamily.semibold, fontSize: 12, lineHeight: 18 },
  tabTextLive: { color: color.accent.onPrimary },
  save: { position: 'absolute', right: 0, top: 0 },
  teams: {
    alignItems: 'center',
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingHorizontal: space[20],
    paddingVertical: space[16],
  },
  centre: { alignItems: 'center', flex: 1 },
  vs: { color: color.text.primary, fontFamily: fontFamily.bold, fontSize: 28, lineHeight: 34 },
  score: {
    color: color.text.primary,
    fontFamily: fontFamily.bold,
    fontSize: 28,
    fontVariant: ['tabular-nums'],
    lineHeight: 34,
  },
  liveScore: { color: color.accent.primary },
  divider: { backgroundColor: color.accent.primary, height: 1, marginHorizontal: space[20], opacity: 0.5 },
  prediction: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingHorizontal: space[16],
    paddingVertical: space[8],
  },
  summary: { flex: 1, gap: space[4] },
});
