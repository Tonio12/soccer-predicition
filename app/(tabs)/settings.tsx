import { useSaved } from '@/src/store/saved';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import { useRouter } from 'expo-router';

import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SettingsRow } from '@/src/components/ui/SettingsRow';
import { Sheet } from '@/src/components/ui/Sheet';
import { Text } from '@/src/components/ui/Text';
import { COMPETITIONS } from '@/src/data/demo';
import { formatTimezoneLabel } from '@/src/lib/datetime';
import { uniqueCompetitions } from '@/src/lib/filter';
import { useCatalog } from '@/src/store/catalog';
import { TIMEZONES, useSettings } from '@/src/store/settings';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';

export default function SettingsScreen() {
  const router = useRouter();
  const { bundles, lastUpdated } = useCatalog();
  const { savedIds } = useSaved();
  const { timeZone, setTimeZone, favoriteCompetitionIds, toggleFavorite, plan, setPlan } = useSettings();
  const [planOpen, setPlanOpen] = useState(false);
  const [zoneOpen, setZoneOpen] = useState(false);
  const [leaguesOpen, setLeaguesOpen] = useState(false);
  const leagues = uniqueCompetitions(bundles).length ? uniqueCompetitions(bundles) : [...COMPETITIONS];
  const favoriteNames = leagues
    .filter((league) => favoriteCompetitionIds.includes(league.id))
    .map((league) => league.name);
  const favoriteValue = favoriteNames.length === 0
    ? 'Choose leagues'
    : favoriteNames.length <= 2
      ? favoriteNames.join(', ')
      : `${favoriteNames[0]} +${favoriteNames.length - 1}`;

  return (
    <Screen title="Account" subtitle="Make it yours." showDemoBanner={false} maxWidth={editorial.columnMax}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${plan === 'pro' ? 'Pro preview' : 'Daily preview'}. Preview access. No billing. View plan`}
        onPress={() => setPlanOpen(true)}
        style={styles.planCard}>
        <MaterialCommunityIcons name="crown-outline" size={layout.iconNav} color={color.text.primary} />
        <View style={styles.planCopy}>
          <Text variant="label">{plan === 'pro' ? 'Pro preview' : 'Daily preview'}</Text>
          <Text variant="caption" tone="secondary">
            Preview access · No billing
          </Text>
        </View>
        <View style={styles.planAction}>
          <Text variant="label" tone="accent">
            View plan
          </Text>
          <Icon name="chevron" color={color.accent.primary} size={layout.iconControl} />
        </View>
      </Pressable>

      <View style={styles.section}>
        <Text variant="h2">Your football</Text>
        <View style={styles.group}>
          <SettingsRow
            icon="bookmark"
            label="Saved predictions"
            value={`${savedIds.length} saved`}
            onPress={() => router.push('/(tabs)/saved')}
          />
          <SettingsRow
            icon="campaign"
            label="Campaigns"
            onPress={() => router.push('/(tabs)/campaigns')}
          />
          <SettingsRow
            icon="globe"
            label="Favorite leagues"
            value={favoriteValue}
            last
            onPress={() => setLeaguesOpen(true)}
          />
        </View>
      </View>

      <View style={styles.section}>
        <Text variant="h2">Display preferences</Text>
        <View style={styles.group}>
          <SettingsRow
            icon="clock"
            label="Timezone"
            value={formatTimezoneLabel(timeZone)}
            valuePlacement="below"
            last
            onPress={() => setZoneOpen(true)}
          />
        </View>
      </View>

      <View style={styles.section}><Text variant="h3">Your matchday</Text><Text variant="bodySmall" tone="secondary">{bundles.length ? `${bundles.length} fixtures in your current catalog.` : "Your fixtures will appear when the match service connects."} {lastUpdated ? `Updated ${new Date(lastUpdated).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.` : ''}</Text><Button label="Explore picks" variant="secondary" onPress={() => router.push('/(tabs)/matches')} /></View>
      <View style={styles.brand} accessibilityRole="text" accessibilityLabel="Soccer Predictions">
        <MaterialCommunityIcons name="soccer-field" size={layout.iconNav} color={color.accent.primary} />
        <Text variant="caption" tone="muted">
          Soccer Predictions
        </Text>
      </View>

      <Sheet visible={planOpen} title="Plan" onClose={() => setPlanOpen(false)}>
        <Text variant="bodySmall" tone="secondary" style={styles.sheetLead}>
          Preview settings only. There is no checkout or paid entitlement.
        </Text>
        <View style={styles.chips}>
          <FilterChip label="Daily" selected={plan === 'daily'} onPress={() => setPlan('daily')} />
          <FilterChip label="Pro preview" selected={plan === 'pro'} onPress={() => setPlan('pro')} />
        </View>
        <Text variant="bodySmall" tone="secondary" style={styles.sheetCopy}>
          {plan === 'pro'
            ? 'Pro preview unlocks extra markets when we have stats. This is not a paid plan.'
            : 'Daily shows bookmaker prices and mixed-market slips from that day’s fixtures.'}
        </Text>
        <Button label="Done" onPress={() => setPlanOpen(false)} />
      </Sheet>

      <Sheet visible={zoneOpen} title="Timezone" onClose={() => setZoneOpen(false)}>
        <Text variant="bodySmall" tone="secondary" style={styles.sheetLead}>
          Dates and kickoff times use this zone.
        </Text>
        <ScrollView style={styles.sheetList}>
          {TIMEZONES.map((zone, index) => (
            <SettingsRow
              key={zone}
              label={formatTimezoneLabel(zone)}
              last={index === TIMEZONES.length - 1}
              selected={timeZone === zone}
              accessory="check"
              onPress={() => {
                setTimeZone(zone);
                setZoneOpen(false);
              }}
            />
          ))}
        </ScrollView>
      </Sheet>

      <Sheet visible={leaguesOpen} title="Favorite leagues" onClose={() => setLeaguesOpen(false)}>
        <Text variant="bodySmall" tone="secondary" style={styles.sheetLead}>
          Choose the competitions you follow. Leave empty to see the full catalog.
        </Text>
        <View style={styles.chips}>
          {leagues.map((competition) => (
            <FilterChip
              key={competition.id}
              label={competition.name}
              selected={favoriteCompetitionIds.includes(competition.id)}
              onPress={() => toggleFavorite(competition.id)}
            />
          ))}
        </View>
        <Button label="Done" onPress={() => setLeaguesOpen(false)} />
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  planCard: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[12],
    minHeight: space[64],
    paddingHorizontal: space[16],
    paddingVertical: space[16],
  },
  planCopy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  planAction: {
    alignItems: 'center',
    flexDirection: 'row',
    flexShrink: 0,
    gap: space[4],
  },
  section: {
    gap: space[12],
    marginTop: space[24],
  },
  group: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    overflow: 'hidden',
    paddingHorizontal: space[16],
  },
  brand: {
    alignItems: 'center',
    gap: space[8],
    marginTop: space[24],
    paddingBottom: space[16],
  },
  sheetLead: {
    marginBottom: space[16],
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
    marginBottom: space[16],
  },
  sheetCopy: {
    marginBottom: space[16],
  },
  sheetList: {
    maxHeight: 360,
  },
});
