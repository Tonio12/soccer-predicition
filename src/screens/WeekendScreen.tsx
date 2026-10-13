import { WeekendBoard } from '@/src/components/soccer/WeekendBoard';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { editorial, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import type { WeekendBoard as WeekendBoardData } from '@/src/types/football';
import { StyleSheet, View } from 'react-native';

function hasWeekendSlip(board: WeekendBoardData | null): boolean {
  if (!board) return false;
  return [board.saturday, board.sunday, board.weekend].some(
    (slip) => Boolean(slip && slip.legs.length >= 2),
  );
}

export default function WeekendScreen() {
  const { weekendBoard, loading, refresh } = useCatalog();
  const ready = hasWeekendSlip(weekendBoard);

  return (
    <Screen
      title="Weekend"
      subtitle="Saturday, Sunday, and both days. One pick per match, same book, 70% or above."
      showDemoBanner={false}
      onRefresh={refresh}
      maxWidth={editorial.columnMax}>
      {loading && !weekendBoard ? (
        <Text variant="bodySmall" tone="secondary">
          Loading weekend selections…
        </Text>
      ) : ready ? (
        <View style={styles.board}>
          <WeekendBoard showIntro={false} />
        </View>
      ) : (
        <EmptyState
          title="No weekend selection"
          body="Saturday and Sunday picks appear here when at least two matches on that day are priced at 70% or above."
        />
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  board: {
    paddingTop: space[8],
  },
});
