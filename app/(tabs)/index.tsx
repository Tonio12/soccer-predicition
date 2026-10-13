import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { GlassCard } from '@/src/components/glass/GlassCard';
import { LeagueChipRow } from '@/src/components/glass/LeagueChipRow';
import { SectionHeader } from '@/src/components/glass/SectionHeader';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { CampaignSummary } from '@/src/components/soccer/CampaignSummary';
import { DailyCombination } from '@/src/components/soccer/DailyCombination';
import { MatchCard } from '@/src/components/soccer/MatchCard';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { isLiveCampaign } from '@/src/lib/campaign';
import { formatAgo } from '@/src/lib/catalogStore';
import { useUnseenCampaignWin } from '@/src/lib/campaignCelebrate';
import { useCatalog } from '@/src/store/catalog';
import { useSaved } from '@/src/store/saved';
import { useSettings } from '@/src/store/settings';
import { gradientStyle } from '@/src/theme/gradientStyle';
import { color, editorial, gradient, layout, radius, space } from '@/src/theme/tokens';

export default function HomeScreen() {
  const router = useRouter();
  const { campaign, usingDemo, loading, bundles, refresh, lastUpdated } = useCatalog();
  const { timeZone, favoriteCompetitionIds } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const [league, setLeague] = useState<string | null>(null);
  const { win, dismiss } = useUnseenCampaignWin(
    campaign && isLiveCampaign(campaign) ? [campaign] : [],
  );
  const date = new Intl.DateTimeFormat('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
    timeZone,
  }).format(new Date());

  const upcoming = useMemo(
    () =>
      bundles
        .filter(
          ({ match }) =>
            match.status === 'scheduled' && new Date(match.kickoffUtc).getTime() > Date.now(),
        )
        .sort((a, b) => a.match.kickoffUtc.localeCompare(b.match.kickoffUtc)),
    [bundles],
  );
  const leagues = useMemo(() => {
    const seen = new Map<string, string>();
    upcoming.forEach(({ match }) => seen.set(match.competition.id, match.competition.name));
    const favourites = favoriteCompetitionIds.filter((id) => seen.has(id));
    const others = [...seen.keys()].filter((id) => !favourites.includes(id));
    return [...favourites, ...others].slice(0, 12).map((id) => ({ id, name: seen.get(id) ?? id }));
  }, [upcoming, favoriteCompetitionIds]);
  const shown = upcoming
    .filter(({ match }) => !league || match.competition.id === league)
    .slice(0, 5);

  return (
    <Screen showDemoBanner={usingDemo} maxWidth={editorial.columnMax} onRefresh={refresh}>
      {win ? <CampaignDayWon campaign={win.campaign} day={win.day} onDone={dismiss} /> : null}
      <View style={styles.stack}>
        <View style={styles.headerRow}>
          <View style={styles.flex}>
            <Text variant="caption" tone="muted" style={styles.eyebrow}>
              {date.toUpperCase()}
            </Text>
            <Text accessibilityRole="header" style={styles.brand}>
              Matchday
            </Text>
            {lastUpdated ? (
              <Text variant="caption" tone="muted">
                Updated {formatAgo(lastUpdated)}
              </Text>
            ) : null}
          </View>
          <Pressable
            accessibilityRole="link"
            accessibilityLabel="Open saved predictions"
            onPress={() => router.push('/(tabs)/saved')}
            style={styles.round}>
            <Icon name="bookmark" size={layout.iconNav} color={color.accent.primary} />
          </Pressable>
        </View>

        {leagues.length > 0 ? (
          <LeagueChipRow items={leagues} selectedId={league} onSelect={setLeague} />
        ) : null}

        <Pressable
          accessibilityRole="link"
          accessibilityLabel="Open campaigns"
          onPress={() => router.push('/(tabs)/campaigns')}
          style={styles.hero}>
          <Text variant="caption" style={styles.heroEyebrow}>
            {usingDemo ? 'DEMO PREVIEW' : 'YOUR CAMPAIGN'}
          </Text>
          <Text style={styles.heroTitle}>Build your own odds target</Text>
          <Text variant="bodySmall" style={styles.heroBody}>
            Pick the combined odds, the markets and the leagues. Every leg stays visible.
          </Text>
          <View style={styles.heroCta}>
            <Text variant="label" style={styles.heroCtaText}>
              Open builder
            </Text>
            <Icon name="arrow" size={layout.iconControl} color={color.accent.onPrimary} />
          </View>
        </Pressable>

        <DailyCombination />

        <View style={styles.section}>
          <SectionHeader title="Your campaign" onAction={() => router.push('/(tabs)/campaigns')} />
          <GlassCard>
            <CampaignSummary demo={usingDemo} campaign={campaign} loading={loading} compact />
          </GlassCard>
        </View>

        <View style={styles.section}>
          <SectionHeader
            title={league ? 'League matches' : favoriteCompetitionIds.length ? 'Your leagues' : 'Coming up'}
            onAction={() => router.push('/(tabs)/matches')}
          />
          {shown.length === 0 ? (
            <Text tone="secondary">No upcoming matches for this league yet.</Text>
          ) : (
            shown.map((bundle) => (
              <MatchCard
                key={bundle.match.id}
                bundle={bundle}
                timeZone={timeZone}
                saved={isSaved(bundle.match.id)}
                onToggleSave={() =>
                  toggleSaved(
                    bundle.match.id,
                    `${bundle.match.home.name} vs ${bundle.match.away.name}`,
                  )
                }
              />
            ))
          )}
          <Pressable
            accessibilityRole="link"
            onPress={() => router.push('/(tabs)/weekend')}
            style={styles.weekend}>
            <Icon name="calendar" size={layout.iconControl} color={color.accent.primary} />
            <Text variant="label" tone="accent">
              Weekend board
            </Text>
          </Pressable>
        </View>

        <Text variant="caption" tone="muted" style={styles.disclaimer}>
          Predictions are estimates, not guarantees.
        </Text>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  stack: { gap: space[24], paddingTop: space[8] },
  headerRow: { alignItems: 'center', flexDirection: 'row', gap: space[12] },
  flex: { flex: 1 },
  eyebrow: { letterSpacing: 1.5 },
  brand: {
    color: color.text.primary,
    fontFamily: editorial.headingFamily,
    fontSize: editorial.headingSize,
    lineHeight: editorial.headingLine,
  },
  round: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderRadius: radius.pill,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  hero: {
    backgroundColor: color.accent.subtle,
    borderRadius: radius.card + 8,
    ...gradientStyle(gradient.hero),
    gap: space[8],
    padding: space[20],
  },
  heroEyebrow: { color: color.text.secondary, letterSpacing: 1.5 },
  heroTitle: {
    color: color.text.primary,
    fontFamily: editorial.headingFamily,
    fontSize: 32,
    lineHeight: 36,
  },
  heroBody: { color: color.text.secondary },
  heroCta: {
    alignItems: 'center',
    alignSelf: 'flex-start',
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingHorizontal: space[20],
  },
  heroCtaText: { color: color.accent.onPrimary },
  section: { gap: space[12] },
  weekend: {
    alignItems: 'center',
    alignSelf: 'center',
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
  },
  disclaimer: { textAlign: 'center' },
});
