import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { fetchMatch } from '@/src/api/client';

import { CandidateMarkets } from '@/src/components/soccer/CandidateMarkets';
import { KeyEvidence } from '@/src/components/soccer/KeyEvidence';
import { MatchOutcomeTable } from '@/src/components/soccer/MatchOutcomeTable';
import { SaveButton } from '@/src/components/soccer/SaveButton';
import { StatComparison } from '@/src/components/soccer/StatComparison';
import { TeamForm } from '@/src/components/soccer/TeamForm';
import { TopRecommendation } from '@/src/components/soccer/TopRecommendation';
import { Button } from '@/src/components/ui/Button';
import { Crest } from '@/src/components/ui/Crest';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { formatKickoff, isStale } from '@/src/lib/datetime';
import { areProbabilitiesValid, displayPercents, pickLine } from '@/src/lib/probabilities';
import { pickTeamName } from '@/src/lib/teamNames';
import { color, editorial, layout, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';

const TABS = [
  { id: 'prediction', label: 'Prediction' },
  { id: 'stats', label: 'Team stats' },
  { id: 'h2h', label: 'H2H' },
] as const;

type TabId = (typeof TABS)[number]['id'];

export default function MatchDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { getBundle, upsertBundle, loading, usingDemo } = useCatalog();
  const { showToast } = useToast();
  const { timeZone, isPro } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const cached = id ? getBundle(id) : undefined;
  const [bundle, setBundle] = useState(cached);
  const [refresh, setRefresh] = useState(0);
  const [tab, setTab] = useState<TabId>('prediction');
  const [marketsOpen, setMarketsOpen] = useState(false);

  useEffect(() => {
    if (cached) setBundle(cached);
  }, [cached]);

  useEffect(() => {
    if (!id || usingDemo) return;
    let cancelled = false;
    fetchMatch(id)
      .then((full) => {
        if (cancelled) return;
        upsertBundle(full);
        setBundle(full);
      })
      .catch(() => {
        if (cancelled) return;
        showToast("Couldn't load this match", {
          tone: 'error',
          action: { label: 'Retry', onPress: () => setRefresh((value) => value + 1) },
        });
      });
    return () => {
      cancelled = true;
    };
  }, [id, refresh, showToast, upsertBundle, usingDemo]);

  if (!bundle) {
    return (
      <Screen title="Match Notebook" showDemoBanner={false}>
        <EmptyState
          title={loading ? 'Loading match' : 'Match not found'}
          body={
            loading
              ? 'Fetching the latest match details.'
              : 'This fixture is not in the current catalog.'
          }
          action={
            loading ? undefined : <Button label="Go back" variant="secondary" onPress={() => router.back()} />
          }
        />
      </Screen>
    );
  }

  const {
    match,
    prediction,
    probabilitiesInvalid,
    withheldReason,
    homeForm,
    awayForm,
    stats,
    bookmakerOdds,
    evidenceCoverage,
    sampleProjections,
    headToHead,
    evidenceLayers,
    candidates,
    headlinePick,
  } = bundle;
  const saved = isSaved(match.id);
  const stale = isStale(match.updatedAt);
  const percents =
    prediction && areProbabilitiesValid(prediction.probabilities)
      ? displayPercents(prediction.probabilities)
      : null;
  const fallbackLine =
    prediction && percents && !probabilitiesInvalid
      ? pickLine({
          pick: prediction.predictedOutcome,
          homeName: match.home.name,
          awayName: match.away.name,
          percent: percents[prediction.predictedOutcome],
          finished: match.status === 'finished',
        })
      : null;
  const h2hMeetings = headToHead?.meetings ?? [];
  const h2hCount = h2hMeetings.length || Math.max(
    evidenceCoverage?.home.h2hMatches ?? 0,
    evidenceCoverage?.away.h2hMatches ?? 0,
  );

  return (
    <Screen showDemoBanner maxWidth={editorial.columnMax}>
      <View style={styles.toolbar}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Back to match list"
          onPress={() => router.back()}
          style={styles.back}>
          <Icon name="chevronBack" color={color.accent.primary} size={layout.iconControl} />
          <Text variant="label" tone="accent">
            Match details
          </Text>
        </Pressable>
        <Text variant="h2" style={styles.title}>
          Match Notebook
        </Text>
        <SaveButton
          saved={saved}
          homeName={match.home.name}
          awayName={match.away.name}
          onToggle={() => toggleSaved(match.id, `${match.home.name} vs ${match.away.name}`)}
        />
      </View>

      <View style={styles.identity}>
        <Text variant="caption" tone="muted">
          {match.competition.name} · {formatKickoff(match.kickoffUtc, timeZone)}
        </Text>
        <View style={styles.teams}>
          <View style={styles.team}>
            <Crest name={match.home.name} uri={match.home.crestUrl} size={layout.crestCard} />
            <Text variant="h3">{pickTeamName(match.home.name)}</Text>
          </View>
          <Text variant="bodySmall" tone="muted">
            vs
          </Text>
          <View style={[styles.team, styles.teamAway]}>
            <Crest name={match.away.name} uri={match.away.crestUrl} size={layout.crestCard} />
            <Text variant="h3" style={styles.teamAwayText}>
              {pickTeamName(match.away.name)}
            </Text>
          </View>
        </View>
      </View>

      <SegmentedTabs
        tabs={[...TABS]}
        value={tab}
        onChange={(id) => setTab(id as TabId)}
        appearance="filled"
        accessibilityLabel="Match notebook sections"
      />

      {tab === 'prediction' ? (
        <View style={styles.stack}>
          <MatchOutcomeTable
            prediction={prediction}
            homeName={match.home.name}
            awayName={match.away.name}
            invalid={probabilitiesInvalid}
            withheldReason={withheldReason}
            bookmakerOdds={bookmakerOdds}
          />
          <TopRecommendation headlinePick={headlinePick} fallbackLabel={fallbackLine} />
          <KeyEvidence
            prediction={prediction}
            projections={sampleProjections}
            evidenceLayers={evidenceLayers}
            homeName={match.home.name}
            awayName={match.away.name}
          />
          <Button
            label={saved ? 'Saved prediction' : 'Save prediction'}
            onPress={() => toggleSaved(match.id, `${match.home.name} vs ${match.away.name}`)}
            icon={
              <Icon
                name={saved ? 'bookmarkFilled' : 'bookmark'}
                color={color.accent.onPrimary}
                size={layout.iconControl}
              />
            }
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={marketsOpen ? 'Hide markets' : 'Browse markets'}
            onPress={() => setMarketsOpen((open) => !open)}
            style={styles.browse}>
            <Text variant="label" tone="accent">
              {marketsOpen ? 'Hide markets' : 'Browse markets'}
            </Text>
          </Pressable>
          {marketsOpen ? <CandidateMarkets candidates={candidates ?? []} isPro={isPro} /> : null}
          {stale ? (
            <Text variant="caption" tone="muted">
              Source data may be stale for this provider.
            </Text>
          ) : null}
        </View>
      ) : null}

      {tab === 'stats' ? (
        <View style={styles.stack}>
          <StatComparison homeName={match.home.name} awayName={match.away.name} rows={stats} />
          <TeamForm teamName={match.home.name} items={homeForm} timeZone={timeZone} />
          <TeamForm teamName={match.away.name} items={awayForm} timeZone={timeZone} />
        </View>
      ) : null}

      {tab === 'h2h' ? (
        <View style={styles.stack}>
          <Text variant="h3">Head-to-head</Text>
          {h2hMeetings.length ? (
            <>
              <Text variant="body" tone="secondary">
                Last {h2hMeetings.length} meeting{h2hMeetings.length === 1 ? '' : 's'}
                {headToHead?.under15Hits != null && headToHead.meetingsUsed
                  ? ` · Under 1.5 in ${headToHead.under15Hits} of ${headToHead.meetingsUsed}`
                  : ''}
                .
              </Text>
              {h2hMeetings.map((meeting) => (
                <View key={`${meeting.fixtureId}-${meeting.kickoffUtc}`} style={styles.h2hRow}>
                  <Text variant="caption" tone="muted">
                    {formatKickoff(meeting.kickoffUtc, timeZone)}
                    {meeting.competition ? ` · ${meeting.competition}` : ''}
                  </Text>
                  <Text variant="body">
                    {meeting.homeName} {meeting.homeGoals}-{meeting.awayGoals} {meeting.awayName}
                  </Text>
                  <Text variant="caption" tone="muted">
                    {meeting.totalGoals} goals · {meeting.totalGoals > 1.5 ? 'Over' : 'Under'} 1.5
                  </Text>
                </View>
              ))}
              <Text variant="caption" tone="muted">
                Match result, BTTS and goal totals blend this head-to-head with the team sample. If
                one side dominates the meetings, opposing tips are capped or withheld.
                {evidenceLayers?.summary ? ` · ${evidenceLayers.summary}.` : ''}
              </Text>
            </>
          ) : (
            <>
              <Text variant="body" tone="secondary">
                {h2hCount > 0
                  ? `${h2hCount} recent meeting${h2hCount === 1 ? '' : 's'} in this fixture’s team sample.`
                  : 'No head-to-head meetings available for this fixture yet.'}
              </Text>
              <Text variant="caption" tone="muted">
                H2H is fetched from API-Football when team mappings exist, otherwise from local
                finished meetings.
              </Text>
            </>
          )}
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  toolbar: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    marginBottom: space[16],
    minHeight: layout.touch,
  },
  back: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
    minHeight: layout.touch,
    maxWidth: 120,
  },
  title: {
    flex: 1,
    textAlign: 'center',
  },
  identity: {
    gap: space[12],
    marginBottom: space[16],
  },
  teams: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  team: {
    alignItems: 'center',
    flex: 1,
    flexDirection: 'row',
    gap: space[8],
    minWidth: 0,
  },
  teamAway: {
    justifyContent: 'flex-end',
  },
  teamAwayText: {
    textAlign: 'right',
  },
  stack: {
    gap: space[24],
    marginTop: space[20],
    paddingBottom: space[24],
  },
  h2hRow: {
    gap: space[4],
  },
  browse: {
    alignItems: 'center',
    minHeight: layout.touch,
    justifyContent: 'center',
  },
});
