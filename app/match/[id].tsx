import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { fetchMatch } from '@/src/api/client';

import { MarketCard } from '@/src/components/soccer/MarketCard';
import { MatchHeader } from '@/src/components/soccer/MatchHeader';
import { OutcomeProbability } from '@/src/components/soccer/OutcomeProbability';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { PredictionExplanation } from '@/src/components/soccer/PredictionExplanation';
import { PredictionResult } from '@/src/components/soccer/PredictionResult';
import { PredictionSummary } from '@/src/components/soccer/PredictionSummary';
import { SaveButton } from '@/src/components/soccer/SaveButton';
import { StatComparison } from '@/src/components/soccer/StatComparison';
import { TeamForm } from '@/src/components/soccer/TeamForm';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { formatTimestamp, isStale } from '@/src/lib/datetime';
import { color, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';

export default function MatchDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const { getBundle, upsertBundle, loading, source } = useCatalog();
  const { timeZone, isPro } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const cached = id ? getBundle(id) : undefined;
  const [bundle, setBundle] = useState(cached);
  const wide = width >= layout.breakpointMd;

  useEffect(() => {
    if (cached) setBundle(cached);
  }, [cached]);

  useEffect(() => {
    if (!id || source === 'demo-fallback') return;
    let cancelled = false;
    fetchMatch(id)
      .then((full) => {
        if (cancelled) return;
        upsertBundle(full);
        setBundle(full);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [id, upsertBundle, source]);

  if (!bundle) {
    return (
      <Screen title="Match" showDemoBanner={false}>
        <EmptyState
          title={loading ? 'Loading match' : 'Match not found'}
          body={
            loading
              ? 'Fetching the latest match details.'
              : 'This fixture is not in the current catalog.'
          }
          action={loading ? undefined : <Button label="Go back" variant="secondary" onPress={() => router.back()} />}
        />
      </Screen>
    );
  }

  const { match, prediction, probabilitiesInvalid, withheldReason, homeForm, awayForm, stats, markets, bookmakerOdds } =
    bundle;
  const saved = isSaved(match.id);
  const stale = isStale(match.updatedAt);
  const extraMarkets = markets ?? [];

  const analysis = (
    <View style={styles.stack}>
      <OutcomeProbability
        prediction={prediction}
        invalid={probabilitiesInvalid}
        withheldReason={withheldReason}
        bookmakerOdds={bookmakerOdds}
      />
      <PredictionSummary
        prediction={prediction}
        invalid={probabilitiesInvalid}
        withheldReason={withheldReason}
        timeZone={timeZone}
        matchId={match.id}
        bookmakerOdds={bookmakerOdds}
      />
      <PredictionExplanation prediction={prediction} />
      <View style={styles.markets}>
        <Text variant="h3">Extra markets</Text>
        {isPro ? (
          extraMarkets.length > 0 ? (
            extraMarkets.map((market) => (
              <MarketCard key={market.id} market={market} timeZone={timeZone} />
            ))
          ) : (
            <Text variant="body" tone="secondary">
              No published corners or shots markets for this match.
            </Text>
          )
        ) : (
          <PlanGate
            title="Pro markets"
            body="Corners and shots stay in the Pro preview. 1X2 model odds are already on this match."
          />
        )}
      </View>
      <TeamForm teamName={match.home.name} items={homeForm} timeZone={timeZone} />
      <TeamForm teamName={match.away.name} items={awayForm} timeZone={timeZone} />
      <StatComparison homeName={match.home.name} awayName={match.away.name} rows={stats} />
      <PredictionResult match={match} prediction={prediction} timeZone={timeZone} />
      <View style={styles.meta}>
        <Text variant="bodySmall" tone="secondary">
          Display timezone: {timeZone}
        </Text>
        <Text variant="bodySmall" tone="secondary">
          Source updated {formatTimestamp(match.updatedAt, timeZone)}
          {stale ? ' · Stale for this demo provider (older than 12 hours)' : ''}
        </Text>
        {prediction ? (
          <Text variant="caption" tone="muted">
            Pre-match prediction is stored separately from the live or final score.
          </Text>
        ) : null}
      </View>
    </View>
  );

  return (
    <Screen showDemoBanner>
      <View style={styles.toolbar}>
        <Button label="Back" variant="tertiary" compact onPress={() => router.back()} />
        <SaveButton
          saved={saved}
          homeName={match.home.name}
          awayName={match.away.name}
          onToggle={() => toggleSaved(match.id, `${match.home.name} vs ${match.away.name}`)}
        />
      </View>
      <View style={wide ? styles.wide : styles.stack}>
        <View style={wide ? styles.main : undefined}>
          <MatchHeader match={match} timeZone={timeZone} />
          {!wide ? analysis : null}
        </View>
        {wide ? <View style={styles.support}>{analysis}</View> : null}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  toolbar: {
    alignItems: 'center',
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: space[16],
  },
  stack: {
    gap: space[32],
    paddingBottom: space[24],
  },
  wide: {
    flexDirection: 'row',
    gap: space[32],
    alignItems: 'flex-start',
  },
  main: {
    flex: 1,
    minWidth: 0,
  },
  support: {
    gap: space[32],
    width: layout.supportColumn,
  },
  markets: {
    gap: space[12],
  },
  meta: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.button,
    borderWidth: 1,
    gap: space[8],
    padding: space[16],
  },
});
