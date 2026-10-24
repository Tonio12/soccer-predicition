import { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { PickCard } from '@/src/components/board/PickCard';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { useBoard } from '@/src/hooks/useBoard';
import { isBookmakerBacked } from '@/src/lib/campaignBuilder';
import { formatAgo } from '@/src/lib/catalogStore';
import { useSettings } from '@/src/store/settings';
import { editorial, space } from '@/src/theme/tokens';

type Filter = 'all' | 'backed' | 'value';

/** Ranked best pick for every priced match in the next day and a half. Nothing to set first. */
export function BestPicksScreen({ onAll }: { onAll: () => void }) {
  const { timeZone } = useSettings();
  const { board, loading, failed, refresh } = useBoard();
  const [filter, setFilter] = useState<Filter>('all');
  const picks = useMemo(() => {
    const all = board?.picks ?? [];
    return filter === 'backed'
      ? all.filter((pick) => isBookmakerBacked(pick))
      : filter === 'value'
        ? all.filter((pick) => pick.good_value)
        : all;
  }, [board, filter]);

  return (
    <Screen
      title="Picks"
      subtitle="Best available pick for every priced match, ranked."
      showDemoBanner={false}
      maxWidth={editorial.columnMax}
      onRefresh={refresh}>
      <View style={styles.stack}>
        <View style={styles.chips}>
          <FilterChip label="All" selected={filter === 'all'} onPress={() => setFilter('all')} />
          <FilterChip label="Bookmaker backed" selected={filter === 'backed'} onPress={() => setFilter('backed')} />
          <FilterChip label="Good value" selected={filter === 'value'} onPress={() => setFilter('value')} />
        </View>
        {board ? (
          <Text variant="caption" tone="muted">
            {board.matchesWithPrice} of {board.matches} matches have a price · updated{' '}
            {formatAgo(board.generatedAt)}
            {board.duplicatesMerged ? ` · ${board.duplicatesMerged} duplicate listings merged` : ''}
          </Text>
        ) : null}
        {loading ? (
          <GlassCard>
            <Text tone="secondary">Loading today's picks…</Text>
          </GlassCard>
        ) : failed ? (
          <GlassCard>
            <Text tone="warning">The picks didn't load.</Text>
            <Button label="Try again" variant="secondary" onPress={() => refresh()} />
          </GlassCard>
        ) : picks.length === 0 ? (
          <GlassCard>
            <Text tone="secondary">
              {filter === 'all'
                ? 'No match has a usable price yet. Prices are read automatically for matches kicking off in the next 72 hours.'
                : filter === 'backed'
                  ? 'None of today’s picks are backed by a bookmaker price yet. Show all picks to see the early estimates, which are labelled.'
                  : 'No pick clears the value check at its price. Show all picks to see the rest.'}
            </Text>
            {filter !== 'all' ? (
              <Button label="Show all picks" variant="secondary" onPress={() => setFilter('all')} />
            ) : null}
          </GlassCard>
        ) : (
          picks.map((pick, index) => (
            <PickCard key={pick.match_id} pick={pick} timeZone={timeZone} rank={index + 1} />
          ))
        )}
        <Button label="All fixtures and results" variant="secondary" onPress={onAll} />
        {board ? (
          <Text variant="caption" tone="muted" style={styles.note}>
            {board.note}
          </Text>
        ) : null}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  stack: { gap: space[12] },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space[8] },
  note: { textAlign: 'center' },
});
