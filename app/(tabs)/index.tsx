import { useRouter } from 'expo-router';
import { ImageBackground, Pressable, StyleSheet, View } from 'react-native';
import { DailyCombination } from '@/src/components/soccer/DailyCombination';
import { CampaignSummary } from '@/src/components/soccer/CampaignSummary';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { MatchCard } from '@/src/components/soccer/MatchCard';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { Icon } from '@/src/components/ui/Icon';
import { isLiveCampaign } from '@/src/lib/campaign';
import { useUnseenCampaignWin } from '@/src/lib/campaignCelebrate';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import { useSaved } from '@/src/store/saved';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';

export default function HomeScreen() {
  const router = useRouter();
  const { campaign, usingDemo, loading, bundles } = useCatalog();
  const { timeZone, favoriteCompetitionIds } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const { win, dismiss } = useUnseenCampaignWin(campaign && isLiveCampaign(campaign) ? [campaign] : []);
  const date = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone }).format(new Date());
  const upcoming = bundles.filter(({ match }) => match.status === 'scheduled' && new Date(match.kickoffUtc).getTime() > Date.now() && (!favoriteCompetitionIds.length || favoriteCompetitionIds.includes(match.competition.id))).sort((a,b) => a.match.kickoffUtc.localeCompare(b.match.kickoffUtc)).slice(0,3);
  return <Screen showDemoBanner={usingDemo} maxWidth={editorial.columnMax}>
    {win ? <CampaignDayWon campaign={win.campaign} day={win.day} onDone={dismiss} /> : null}
    <View style={styles.stack}>
      <View style={styles.brandRow}>
        <View style={styles.flex}><Text style={styles.brand}>SOCCER PREDICTIONS</Text><Text variant="caption" tone="muted" style={styles.eyebrow}>MATCHDAY JOURNAL</Text></View>
        <Pressable accessibilityRole="link" accessibilityLabel="Open saved predictions" onPress={() => router.push('/(tabs)/saved')} style={styles.saved}><Icon name="bookmark" size={layout.iconNav} color={color.accent.primary} /></Pressable>
      </View>
      <ImageBackground source={require('../../assets/images/matchday-journal-stadium.png')} style={styles.hero} imageStyle={styles.heroImage} accessibilityLabel="Football stadium at sunset">
        <View style={styles.heroCopy}><Text accessibilityRole="header" style={styles.title}>Your{'\n'}matchday</Text><Text variant="bodySmall" style={styles.white}>{date}</Text></View>
      </ImageBackground>
      <DailyCombination />
      <View style={styles.section}><Text variant="h2">Your campaign</Text><CampaignSummary demo={usingDemo} campaign={campaign} loading={loading} compact /></View>
      {upcoming.length > 0 && <View style={styles.section}><View style={styles.brandRow}><Text variant="h2" style={styles.flex}>{favoriteCompetitionIds.length ? 'Your leagues' : 'Coming up'}</Text><Pressable accessibilityRole="link" onPress={() => router.push('/(tabs)/matches')} style={styles.saved}><Text variant="label" tone="accent">See all</Text></Pressable></View>{upcoming.map(bundle => <MatchCard key={bundle.match.id} bundle={bundle} timeZone={timeZone} saved={isSaved(bundle.match.id)} onToggleSave={() => toggleSaved(bundle.match.id, `${bundle.match.home.name} vs ${bundle.match.away.name}`)} />)}</View>}
      <Text variant="caption" tone="muted" style={styles.disclaimer}>Predictions are estimates, not guarantees.</Text>
    </View>
  </Screen>;
}
const styles = StyleSheet.create({
  stack: { gap: space[24], paddingTop: space[8] },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: space[12] },
  brand: { fontFamily: editorial.headingFamily, fontSize: 24, lineHeight: 30, color: color.text.primary },
  eyebrow: { letterSpacing: 1.5 },
  flex: { flex: 1 },
  saved: { minWidth: layout.touch, minHeight: layout.touch, alignItems: 'center', justifyContent: 'center' },
  hero: {
    width: '100%',
    height: editorial.heroHeight,
    justifyContent: 'flex-end',
    overflow: 'hidden',
    borderRadius: radius.input,
    backgroundColor: color.text.primary,
  },
  heroImage: { borderRadius: radius.input },
  heroCopy: { padding: space[16], gap: space[4] },
  title: { fontFamily: editorial.headingFamily, fontSize: editorial.headingSize, lineHeight: editorial.headingLine, color: color.accent.onPrimary },
  white: { color: color.accent.onPrimary },
  section: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: color.border.subtle, paddingTop: space[20], gap: space[12] },
  disclaimer: { textAlign: 'center' },
});
