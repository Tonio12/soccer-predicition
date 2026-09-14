import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';

import { DateStrip } from '@/src/components/soccer/DateStrip';
import { MatchCard } from '@/src/components/soccer/MatchCard';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { ErrorState } from '@/src/components/ui/ErrorState';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Screen } from '@/src/components/ui/Screen';
import { SearchField } from '@/src/components/ui/SearchField';
import { Sheet } from '@/src/components/ui/Sheet';
import { MatchCardSkeleton } from '@/src/components/ui/Skeleton';
import { Text } from '@/src/components/ui/Text';
import { COMPETITIONS } from '@/src/data/demo';
import { addDaysKey, formatLongDate, isoFromDateKey, todayKey } from '@/src/lib/datetime';
import { filterBundles, groupByCompetition } from '@/src/lib/filter';
import { space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useMatchesFilter } from '@/src/store/filters';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';
import type { MatchStatus } from '@/src/types/football';

const STATUSES: { id: MatchStatus; label: string }[] = [
  { id: 'scheduled', label: 'Scheduled' },
  { id: 'live', label: 'Live' },
  { id: 'finished', label: 'Finished' },
  { id: 'postponed', label: 'Postponed' },
  { id: 'cancelled', label: 'Cancelled' },
];

export default function MatchesScreen() {
  const { bundles, loading, error, reload } = useCatalog();
  const { timeZone } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const filters = useMatchesFilter();
  const [calendarOpen, setCalendarOpen] = useState(false);
  const filtered = filterBundles(bundles, {
    dateKey: filters.dateKey,
    query: filters.query,
    leagueIds: filters.leagueIds,
    statuses: filters.statuses,
    timeZone,
  });
  const grouped = groupByCompetition(filtered);
  const calendarKeys = Array.from({ length: 14 }, (_, index) => addDaysKey(todayKey(timeZone), index - 1));
  const filtersActive =
    filters.query.length > 0 || filters.leagueIds.length > 0 || filters.statuses.length > 0;

  return (
    <Screen title="Matches" scroll={false}>
      <SearchField value={filters.query} onChangeText={filters.setQuery} />
      <View style={styles.block}>
        <DateStrip
          timeZone={timeZone}
          selectedKey={filters.dateKey}
          onSelect={filters.setDateKey}
          onOpenCalendar={() => setCalendarOpen(true)}
        />
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
        {COMPETITIONS.map((competition) => (
          <FilterChip
            key={competition.id}
            label={competition.name}
            selected={filters.leagueIds.includes(competition.id)}
            onPress={() => filters.toggleLeague(competition.id)}
          />
        ))}
      </ScrollView>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
        {STATUSES.map((status) => (
          <FilterChip
            key={status.id}
            label={status.label}
            selected={filters.statuses.includes(status.id)}
            onPress={() => filters.toggleStatus(status.id)}
          />
        ))}
      </ScrollView>
      {loading && bundles.length === 0 ? (
        <View style={styles.list}>
          <MatchCardSkeleton />
          <MatchCardSkeleton />
        </View>
      ) : error && bundles.length === 0 ? (
        <ErrorState body={error} onRetry={() => reload()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No matches match these filters"
          body={
            filters.query
              ? `Nothing found for “${filters.query}”. Clear search or reset filters to see the demo catalog.`
              : 'Try another date, league, or status.'
          }
          action={filtersActive ? <Button label="Reset filters" variant="secondary" onPress={filters.reset} /> : undefined}
        />
      ) : (
        <ScrollView contentContainerStyle={styles.list} showsVerticalScrollIndicator={false}>
          {error ? (
            <ErrorState body={error} onRetry={() => reload()} />
          ) : null}
          {grouped.map((group) => (
            <View key={group.name} style={styles.group}>
              <Text variant="h2">{group.name}</Text>
              {group.bundles.map((bundle) => (
                <MatchCard
                  key={bundle.match.id}
                  bundle={bundle}
                  timeZone={timeZone}
                  saved={isSaved(bundle.match.id)}
                  onToggleSave={() =>
                    toggleSaved(bundle.match.id, `${bundle.match.home.name} vs ${bundle.match.away.name}`)
                  }
                />
              ))}
            </View>
          ))}
        </ScrollView>
      )}
      <Sheet visible={calendarOpen} title="Choose a date" onClose={() => setCalendarOpen(false)}>
        <View style={styles.calendarList}>
          {calendarKeys.map((key) => (
            <Button
              key={key}
              variant={key === filters.dateKey ? 'primary' : 'secondary'}
              label={key === todayKey(timeZone) ? `Today · ${formatLongDate(isoFromDateKey(key), timeZone)}` : formatLongDate(isoFromDateKey(key), timeZone)}
              onPress={() => {
                filters.setDateKey(key);
                setCalendarOpen(false);
              }}
            />
          ))}
        </View>
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  block: {
    marginVertical: space[16],
  },
  chips: {
    gap: space[8],
    marginBottom: space[12],
    paddingRight: space[16],
  },
  list: {
    gap: space[16],
    paddingBottom: space[32],
    paddingTop: space[8],
  },
  group: {
    gap: space[12],
  },
  calendarList: {
    gap: space[8],
  },
});
