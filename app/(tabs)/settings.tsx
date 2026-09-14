import { useRouter } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { COMPETITIONS } from '@/src/data/demo';
import { space } from '@/src/theme/tokens';
import { TIMEZONES, useSettings } from '@/src/store/settings';

export default function SettingsScreen() {
  const router = useRouter();
  const { timeZone, setTimeZone, favoriteCompetitionIds, toggleFavorite, plan, setPlan } = useSettings();

  return (
    <Screen title="Account" showDemoBanner={false}>
      <Button label="Saved predictions" variant="secondary" onPress={() => router.push('/(tabs)/saved')} />
      <View style={styles.section}>
        <Text variant="h2">Plan</Text>
        <Text variant="bodySmall" tone="secondary">
          Daily is the catalog with bookmaker prices and a mixed-market 2.00 slip. Pro preview adds
          corners and shots when we have stats. Tap Pro below — there is no checkout.
        </Text>
        <View style={styles.wrap}>
          <FilterChip label="Daily" selected={plan === 'daily'} onPress={() => setPlan('daily')} />
          <FilterChip label="Pro" selected={plan === 'pro'} onPress={() => setPlan('pro')} />
        </View>
        <Text variant="bodySmall" tone="secondary">
          {plan === 'pro'
            ? 'Pro preview: extra markets are unlocked.'
            : 'Daily: bookmaker prices and today’s mixed-market 2.00 slip.'}
        </Text>
        {plan === 'pro' ? (
          <Button label="Open daily track" variant="secondary" onPress={() => router.push('/campaigns')} />
        ) : null}
      </View>
      <View style={styles.section}>
        <Text variant="h2">Timezone</Text>
        <Text variant="bodySmall" tone="secondary">
          Dates and kickoff times use this zone. Match details also show the zone name.
        </Text>
        <View style={styles.wrap}>
          {TIMEZONES.map((zone) => (
            <FilterChip
              key={zone}
              label={zone}
              selected={timeZone === zone}
              onPress={() => setTimeZone(zone)}
            />
          ))}
        </View>
      </View>
      <View style={styles.section}>
        <Text variant="h2">Favorite leagues</Text>
        <Text variant="bodySmall" tone="secondary">
          Home can focus on these competitions. Leave empty to see the full demo catalog.
        </Text>
        <View style={styles.wrap}>
          {COMPETITIONS.map((competition) => (
            <FilterChip
              key={competition.id}
              label={competition.name}
              selected={favoriteCompetitionIds.includes(competition.id)}
              onPress={() => toggleFavorite(competition.id)}
            />
          ))}
        </View>
      </View>
      <Button
        label="Open component gallery"
        variant="secondary"
        onPress={() => router.push('/gallery')}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  section: {
    gap: space[12],
    marginBottom: space[32],
  },
  wrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
});
