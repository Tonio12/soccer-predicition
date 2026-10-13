import { useRouter } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { MatchCard } from '@/src/components/soccer/MatchCard';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { sortSaved } from '@/src/lib/filter';
import { space, editorial } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';

export default function SavedScreen() {
  const router = useRouter();
  const { bundles, refresh } = useCatalog();
  const { timeZone } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const saved = bundles.filter((bundle) => isSaved(bundle.match.id));
  const { upcoming, completed } = sortSaved(saved);

  return (
    <Screen title="Saved" subtitle="Your football shortlist." maxWidth={editorial.columnMax} onRefresh={refresh}>
      {saved.length === 0 ? (
        <EmptyState
          title="No saved predictions yet"
          body="Save a match from Home or Picks to inspect it later."
          action={<Button label="Explore matches" onPress={() => router.push('/(tabs)/matches')} />}
        />
      ) : (
        <>
          <View style={styles.stack}>
            <Text variant="h2">Upcoming</Text>
            {upcoming.length === 0 ? (
              <Text variant="body" tone="secondary">
                No upcoming saved matches.
              </Text>
            ) : (
              upcoming.map((bundle) => (
                <MatchCard
                  key={bundle.match.id}
                  bundle={bundle}
                  timeZone={timeZone}
                  saved
                  onToggleSave={() =>
                    toggleSaved(bundle.match.id, `${bundle.match.home.name} vs ${bundle.match.away.name}`)
                  }
                />
              ))
            )}
          </View>
          <View style={styles.stack}>
            <Text variant="h2">Completed</Text>
            {completed.length === 0 ? (
              <Text variant="body" tone="secondary">
                No completed saved matches.
              </Text>
            ) : (
              completed.map((bundle) => (
                <MatchCard
                  key={bundle.match.id}
                  bundle={bundle}
                  timeZone={timeZone}
                  saved
                  onToggleSave={() =>
                    toggleSaved(bundle.match.id, `${bundle.match.home.name} vs ${bundle.match.away.name}`)
                  }
                />
              ))
            )}
          </View>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: space[16],
    marginBottom: space[32],
  },
});
