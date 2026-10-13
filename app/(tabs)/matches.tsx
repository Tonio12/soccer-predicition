import { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import { useRefresh } from '@/src/hooks/useRefresh';
import { BestPicksScreen } from '@/src/screens/BestPicksScreen';

import { DateStrip } from '@/src/components/soccer/DateStrip';
import { MatchCard } from '@/src/components/soccer/MatchCard';
import { Button } from '@/src/components/ui/Button';
import { Crest } from '@/src/components/ui/Crest';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SearchField } from '@/src/components/ui/SearchField';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Sheet } from '@/src/components/ui/Sheet';
import { MatchCardSkeleton } from '@/src/components/ui/Skeleton';
import { Text } from '@/src/components/ui/Text';
import { COMPETITIONS } from '@/src/data/demo';
import { addDaysKey, formatLongDate, isoFromDateKey, todayKey } from '@/src/lib/datetime';
import { filterBundles, rankByHeadlinePick, uniqueCompetitions } from '@/src/lib/filter';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useMatchesFilter } from '@/src/store/filters';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';
import type { MatchStatus } from '@/src/types/football';

const FIXTURE_STATUSES: MatchStatus[] = ['scheduled', 'live', 'postponed'];
const RESULT_STATUSES: MatchStatus[] = ['finished', 'cancelled'];

function AllMatches({ onBest }: { onBest: () => void }) {
  const { bundles, loading, error, reload, offline, refresh: refreshCatalog } = useCatalog();
  const { refreshing, refresh } = useRefresh(refreshCatalog);
  const { timeZone } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const filters = useMatchesFilter();
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(Boolean(filters.query));
  const viewStatuses = filters.view === 'results' ? RESULT_STATUSES : FIXTURE_STATUSES;
  const dayBundles = filterBundles(bundles, {
    dateKey: filters.dateKey,
    query: filters.query,
    statuses: viewStatuses,
    timeZone,
  });
  const filtered = rankByHeadlinePick(
    filters.leagueIds.length
      ? dayBundles.filter((bundle) => filters.leagueIds.includes(bundle.match.competition.id))
      : dayBundles,
  );
  // Keep global headline ranking; show a league label when the competition changes.
  const pricedCount = filtered.filter((bundle) => bundle.headlinePick).length;
  const rankedRows = filtered.map((bundle, index) => {
    const previous = index > 0 ? filtered[index - 1] : null;
    const showLeague =
      !previous || previous.match.competition.id !== bundle.match.competition.id;
    return { bundle, showLeague, isFirst: index === 0 };
  });
  const otherLeagues = uniqueCompetitions(dayBundles).filter(
    (competition) => !filters.leagueIds.includes(competition.id),
  );
  const calendarKeys = Array.from({ length: 29 }, (_, index) => addDaysKey(todayKey(timeZone), index - 14));
  const leagues = uniqueCompetitions(bundles).length ? uniqueCompetitions(bundles) : [...COMPETITIONS];
  const selectedLeague = leagues.find((item) => filters.leagueIds.includes(item.id));
  const filterCount =
    filters.leagueIds.length + (filters.view === 'results' ? 1 : 0) + (filters.query ? 1 : 0);
  const filtersActive = filterCount > 0 || filters.dateKey !== todayKey(timeZone);

  return (
    <Screen
      title="Picks"
      showDemoBanner={false}
      showOfflineBanner
      offlineCompact
      onRetry={() => reload()}
      scroll={false}
      onRefresh={refresh}
      maxWidth={editorial.columnMax}
      headerRight={
        <View style={styles.headerRight}>
          <Pressable accessibilityRole="button" accessibilityLabel="Show best picks" onPress={onBest} style={styles.headerIcon}>
            <Icon name="trophy" color={color.accent.primary} size={layout.iconNav} />
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={searchOpen ? 'Hide search' : 'Search matches'}
            onPress={() => setSearchOpen((open) => !open)}
            style={styles.headerIcon}>
            <Icon name="search" color={color.text.primary} size={layout.iconNav} />
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={filterCount ? `Filters, ${filterCount} active` : 'Filters'}
            onPress={() => setFiltersOpen(true)}
            style={styles.headerIcon}>
            <Icon name="filter" color={color.text.primary} size={layout.iconNav} />
            {filterCount > 0 ? (
              <View style={styles.badge}>
                <Text variant="caption" style={styles.badgeText}>
                  {filterCount}
                </Text>
              </View>
            ) : null}
          </Pressable>
        </View>
      }>
      {searchOpen ? (
        <View style={styles.search}>
          <SearchField compact value={filters.query} onChangeText={filters.setQuery} />
        </View>
      ) : null}
      <DateStrip
        timeZone={timeZone}
        selectedKey={filters.dateKey}
        onSelect={filters.setDateKey}
        onOpenCalendar={() => setCalendarOpen(true)}
      />
      <View style={styles.toolbar}>
        <View style={styles.tabs}>
          <SegmentedTabs
            appearance="underline"
            accessibilityLabel="Match view"
            tabs={[
              { id: 'fixtures', label: 'Fixtures' },
              { id: 'results', label: 'Results' },
            ]}
            value={filters.view}
            onChange={(id) => filters.setView(id as 'fixtures' | 'results')}
          />
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`League filter, ${selectedLeague?.name ?? 'all leagues'}`}
          onPress={() => setFiltersOpen(true)}
          style={styles.league}>
          <Text variant="label" tone="secondary" numberOfLines={1}>
            {selectedLeague?.name ?? (filters.leagueIds.length > 1 ? `${filters.leagueIds.length} leagues` : 'All leagues')}
          </Text>
          <Icon name="chevronDown" color={color.text.secondary} size={layout.iconControl} />
        </Pressable>
      </View>
      {loading && bundles.length === 0 ? (
        <View style={styles.list}>
          <MatchCardSkeleton />
          <MatchCardSkeleton />
        </View>
      ) : error && bundles.length === 0 ? (
        <EmptyState
          title="Matches aren’t loading"
          body="We couldn’t refresh the fixtures. Try again in a moment."
          action={<Button label="Try again" onPress={() => reload()} />}
        />
      ) : dayBundles.length === 0 ? (
        <EmptyState
          title={filters.view === 'results' ? 'No results for this date' : 'No fixtures for this date'}
          body={
            filters.query
              ? `Nothing found for “${filters.query}”. Clear search or reset filters.`
              : 'Try another date, league, or switch between fixtures and results.'
          }
          action={filtersActive ? <Button label="Reset filters" variant="secondary" onPress={filters.reset} /> : undefined}
        />
      ) : (
        <ScrollView
          style={styles.listGrow}
          contentContainerStyle={styles.list}
          showsVerticalScrollIndicator={false}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={refresh}
              tintColor={color.accent.primary}
              colors={[color.accent.primary]}
              progressBackgroundColor={color.bg.surface}
            />
          }>
          {filters.view !== 'results' && filtered.length > 0 ? (
            <Text variant="caption" tone="muted" style={styles.emptyLeague}>
              {pricedCount === 0
                ? `No priced picks yet for these ${filtered.length} matches. A pick needs a bookmaker price and a model chance that pass our tests, so each card shows the model's 1X2 lean instead.`
                : `${pricedCount} of ${filtered.length} matches have a priced pick. The rest show the model's 1X2 lean only.`}
            </Text>
          ) : null}
          {filtered.length === 0 ? (
            <Text variant="bodySmall" tone="secondary" style={styles.emptyLeague}>
              No matches in this league on this date.
            </Text>
          ) : null}
          {rankedRows.map(({ bundle, showLeague, isFirst }) => (
            <View key={bundle.match.id} style={showLeague ? styles.group : undefined}>
              {showLeague ? (
                <View style={styles.groupHeader}>
                  <Text variant="label" style={styles.flex}>{bundle.match.competition.name}</Text>
                  {filtersActive && isFirst ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel="Reset filters"
                      onPress={filters.reset}
                      style={styles.reset}>
                      <Text variant="label" tone="accent">
                        Reset filters
                      </Text>
                    </Pressable>
                  ) : null}
                </View>
              ) : null}
              <MatchCard
                bundle={bundle}
                timeZone={timeZone}
                saved={isSaved(bundle.match.id)}
                onToggleSave={() =>
                  toggleSaved(bundle.match.id, `${bundle.match.home.name} vs ${bundle.match.away.name}`)
                }
              />
            </View>
          ))}
          {filters.leagueIds.length === 1 && otherLeagues.length ? (
            <View style={styles.group}>
              <Text variant="h2">Other leagues</Text>
              {otherLeagues.map((competition) => (
                <Pressable
                  key={competition.id}
                  accessibilityRole="button"
                  accessibilityLabel={`Show ${competition.name}`}
                  onPress={() => filters.selectLeague(competition.id)}
                  style={styles.otherLeague}>
                  <Crest name={competition.name} size={layout.crestCard} />
                  <Text variant="label" style={styles.flex}>
                    {competition.name}
                  </Text>
                  <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
                </Pressable>
              ))}
            </View>
          ) : null}
          {offline ? (
            <View style={styles.cached}>
              <Icon name="alert" color={color.text.secondary} size={layout.iconControl} />
              <Text variant="caption" tone="secondary" style={styles.flex}>
                Showing cached results. Reconnect for updates.
              </Text>
            </View>
          ) : null}
        </ScrollView>
      )}
      <Sheet visible={filtersOpen} title="Filters" onClose={() => setFiltersOpen(false)}>
        <Text variant="label">League</Text>
        <View style={styles.chips}>
          <FilterChip
            label="All leagues"
            selected={filters.leagueIds.length === 0}
            onPress={() => filters.selectLeague(null)}
          />
          {leagues.map((competition) => (
            <FilterChip
              key={competition.id}
              label={competition.name}
              selected={filters.leagueIds.includes(competition.id)}
              onPress={() => filters.selectLeague(competition.id)}
            />
          ))}
        </View>
        <Button label="Done" onPress={() => setFiltersOpen(false)} />
      </Sheet>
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
  headerRight: {
    flexDirection: 'row',
    gap: space[8],
  },
  headerIcon: {
    alignItems: 'center',
    borderColor: color.border.subtle,
    borderRadius: radius.pill,
    borderWidth: 1,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  badge: {
    alignItems: 'center',
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    height: space[16],
    justifyContent: 'center',
    minWidth: space[16],
    paddingHorizontal: space[4],
    position: 'absolute',
    right: 0,
    top: 0,
  },
  badgeText: {
    color: color.accent.onPrimary,
  },
  search: {
    marginBottom: space[12],
  },
  toolbar: {
    alignItems: 'flex-end',
    flexDirection: 'row',
    gap: space[12],
    marginBottom: space[8],
    marginTop: space[4],
  },
  tabs: {
    flex: 1,
  },
  league: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
    maxWidth: 140,
    minHeight: layout.touch,
  },
  listGrow: {
    flex: 1,
  },
  list: {
    paddingBottom: space[32],
  },
  emptyLeague: {
    paddingVertical: space[16],
  },
  group: {
    marginBottom: space[16],
  },
  groupHeader: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
    justifyContent: 'space-between',
    marginBottom: space[4],
  },
  reset: {
    minHeight: layout.touch,
    justifyContent: 'center',
  },
  otherLeague: {
    alignItems: 'center',
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    gap: space[12],
    minHeight: layout.touch,
    paddingVertical: space[12],
  },
  flex: {
    flex: 1,
  },
  cached: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    paddingVertical: space[16],
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
    marginBottom: space[8],
    marginTop: space[4],
  },
  calendarList: {
    gap: space[8],
  },
});


/** Picks opens on today's ranked best pick per match; all fixtures are one tap away. */
export default function PicksTab() {
  const [mode, setMode] = useState<'best' | 'all'>('best');
  return mode === 'best' ? (
    <BestPicksScreen onAll={() => setMode('all')} />
  ) : (
    <AllMatches onBest={() => setMode('best')} />
  );
}
