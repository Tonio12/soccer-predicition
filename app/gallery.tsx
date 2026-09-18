import type { ReactNode } from 'react';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { CampaignTrack } from '@/src/components/soccer/CampaignTrack';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { MarketCard } from '@/src/components/soccer/MarketCard';
import { MatchCard } from '@/src/components/soccer/MatchCard';
import { MatchHeader } from '@/src/components/soccer/MatchHeader';
import { OutcomeProbability } from '@/src/components/soccer/OutcomeProbability';
import { PredictionExplanation } from '@/src/components/soccer/PredictionExplanation';
import { PredictionResult } from '@/src/components/soccer/PredictionResult';
import { PredictionSummary } from '@/src/components/soccer/PredictionSummary';
import { StatComparison } from '@/src/components/soccer/StatComparison';
import { TeamForm } from '@/src/components/soccer/TeamForm';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { ErrorState } from '@/src/components/ui/ErrorState';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Input } from '@/src/components/ui/Input';
import { Screen } from '@/src/components/ui/Screen';
import { SearchField } from '@/src/components/ui/SearchField';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Sheet } from '@/src/components/ui/Sheet';
import { CombinationSkeleton, MatchCardSkeleton } from '@/src/components/ui/Skeleton';
import { Text } from '@/src/components/ui/Text';
import { buildDemoCatalog } from '@/src/data/demo';
import { space } from '@/src/theme/tokens';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';

export default function GalleryScreen() {
  const { timeZone } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const catalog = buildDemoCatalog();
  const [tab, setTab] = useState('default');
  const [query, setQuery] = useState('');
  const [email, setEmail] = useState('');
  const [sheetOpen, setSheetOpen] = useState(false);
  const [chipOn, setChipOn] = useState(true);
  const [wonOpen, setWonOpen] = useState(false);
  const valid = catalog[0];
  const missingPrediction = catalog.find((item) => item.prediction === null) ?? catalog[5];
  const invalid = catalog.find((item) => item.probabilitiesInvalid) ?? catalog[8];
  const postponed = catalog.find((item) => item.match.status === 'postponed') ?? catalog[6];
  const finished = catalog.find((item) => item.match.status === 'finished') ?? catalog[3];
  const withheld = catalog.find((item) => item.withheldReason) ?? catalog[9];
  const extraMarket = valid.markets?.[0];

  return (
    <Screen title="Component gallery">
      <Text variant="body" tone="secondary">
        Default, loading, empty, error, selected, disabled, and missing-data examples. Demo data only.
      </Text>

      <Section title="Buttons">
        <Button label="Primary action" />
        <Button label="Secondary" variant="secondary" />
        <Button label="Tertiary" variant="tertiary" />
        <Button label="Remove saved match" variant="destructive" />
        <Button label="Loading" loading />
        <Button label="Disabled" disabled />
        <Button label="Compact" compact variant="secondary" />
      </Section>

      <Section title="Inputs and search">
        <Input label="Display name" value={email} onChangeText={setEmail} placeholder="Alex Morgan" />
        <Input
          label="Email"
          value="not-an-email"
          onChangeText={() => undefined}
          error="Enter an email with an @ symbol, for example alex@example.com."
        />
        <SearchField value={query} onChangeText={setQuery} />
        {query.length > 0 ? (
          <EmptyState title="No results" body={`Nothing found for “${query}”.`} />
        ) : null}
      </Section>

      <Section title="Filters and tabs">
        <FilterChip label="Premier League" selected={chipOn} onPress={() => setChipOn((value) => !value)} />
        <FilterChip label="La Liga" selected={false} onPress={() => undefined} />
        <SegmentedTabs
          tabs={[
            { id: 'default', label: 'Default' },
            { id: 'loading', label: 'Loading' },
          ]}
          value={tab}
          onChange={setTab}
        />
        <Button label="Open sheet" variant="secondary" onPress={() => setSheetOpen(true)} />
      </Section>

      <Section title="States">
        <MatchCardSkeleton />
        <CombinationSkeleton />
        <EmptyState title="Empty" body="There is nothing to show yet." action={<Button label="Explore matches" />} />
        <ErrorState body="The demo request failed." onRetry={() => undefined} />
      </Section>

      <Section title="Match cards">
        <Text variant="label">Default</Text>
        <MatchCard
          bundle={valid}
          timeZone={timeZone}
          saved={isSaved(valid.match.id)}
          onToggleSave={() => toggleSaved(valid.match.id, 'gallery')}
        />
        <Text variant="label">Missing prediction</Text>
        <MatchCard
          bundle={missingPrediction}
          timeZone={timeZone}
          saved={isSaved(missingPrediction.match.id)}
          onToggleSave={() => toggleSaved(missingPrediction.match.id, 'gallery')}
        />
        <Text variant="label">Invalid probabilities</Text>
        <MatchCard
          bundle={invalid}
          timeZone={timeZone}
          saved={false}
          onToggleSave={() => undefined}
        />
        <Text variant="label">Postponed</Text>
        <MatchCard bundle={postponed} timeZone={timeZone} saved={false} onToggleSave={() => undefined} />
      </Section>

      <Section title="Match header and analysis">
        <MatchHeader match={valid.match} timeZone={timeZone} />
        <OutcomeProbability prediction={valid.prediction} />
        <OutcomeProbability prediction={invalid.prediction} invalid />
        <PredictionSummary prediction={valid.prediction} timeZone={timeZone} matchId={valid.match.id} />
        <PredictionExplanation prediction={valid.prediction} />
        <PredictionExplanation prediction={null} />
        <TeamForm teamName={valid.match.home.name} items={valid.homeForm} timeZone={timeZone} />
        <TeamForm teamName="Unavailable sample" items={[]} timeZone={timeZone} />
        <StatComparison homeName="Arsenal" awayName="Chelsea" rows={valid.stats} />
        <PredictionResult match={finished.match} prediction={finished.prediction} timeZone={timeZone} />
        <PredictionResult match={postponed.match} prediction={postponed.prediction} timeZone={timeZone} />
        <Text variant="label">Withheld 1X2</Text>
        <OutcomeProbability prediction={null} withheldReason={withheld.withheldReason} />
        {extraMarket ? <MarketCard market={extraMarket} timeZone={timeZone} /> : null}
        <CampaignTrack
          campaign={{
            id: 'gallery-campaign',
            name: '2.00 odds rollover · 7 days',
            status: 'live',
            days: 2,
            oddsMin: 1.7,
            oddsMax: 2.4,
            legs: [
              {
                dayIndex: 1,
                matchId: valid.match.id,
                label: `${valid.match.home.name} vs ${valid.match.away.name} · ${valid.match.home.name}`,
                market: '1x2',
                probability: 0.52,
                fairOdds: 1.92,
                status: 'pending',
                kickoffUtc: valid.match.kickoffUtc,
              },
            ],
          }}
          timeZone={timeZone}
        />
        <Button label="Play day-won motion" variant="secondary" onPress={() => setWonOpen(true)} />
        {wonOpen ? (
          <CampaignDayWon
            campaign={{
              id: 'gallery-campaign',
              name: '2.00 odds rollover · 7 days',
              status: 'live',
              days: 7,
              oddsMin: 1.7,
              oddsMax: 2.4,
              targetOdds: 2,
              currentDayIndex: 2,
              legs: [],
            }}
            day={{
              dayIndex: 1,
              date: '',
              status: 'won',
              combinedOdds: 2.04,
              book: 'Demo prices',
              legs: catalog.slice(0, 3).map((bundle, index) => ({
                dayIndex: 1,
                matchId: bundle.match.id,
                label: `${bundle.match.home.name} vs ${bundle.match.away.name} · ${bundle.match.home.name}`,
                market: '1x2',
                probability: 0.72,
                fairOdds: 1.25 + index * 0.08,
                status: 'won',
                kickoffUtc: bundle.match.kickoffUtc,
              })),
            }}
            onDone={() => setWonOpen(false)}
          />
        ) : null}
      </Section>

      <Sheet visible={sheetOpen} title="Filter example" onClose={() => setSheetOpen(false)}>
        <Text variant="body" tone="secondary">
          Bottom sheet on small screens, centered dialog on larger screens.
        </Text>
        <Button label="Done" onPress={() => setSheetOpen(false)} />
      </Sheet>
    </Screen>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={styles.section}>
      <Text variant="h2">{title}</Text>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  section: {
    gap: space[16],
    marginTop: space[32],
  },
});
