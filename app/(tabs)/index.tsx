import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import { useRouter } from 'expo-router';
import { Image, Pressable, StyleSheet, View } from 'react-native';
import { DailyCombination } from '@/src/components/soccer/DailyCombination';
import { CampaignSummary } from '@/src/components/soccer/CampaignSummary';
import { Button } from '@/src/components/ui/Button';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';

export default function HomeScreen() {
  const router = useRouter();
  const { campaign, error, loading, usingDemo, reload } = useCatalog();
  const { timeZone, plan } = useSettings();
  const date = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone }).format(new Date());
  return <Screen showDemoBanner={false} maxWidth={editorial.columnMax}>
    <View style={styles.stack}>
      <View style={styles.brandRow}>
        <MaterialCommunityIcons name="soccer-field" size={space[32]} color={color.accent.primary} />
        <Text variant="label" style={styles.brandName}>Soccer Predictions</Text>
        <Pressable accessibilityRole="link" accessibilityLabel={`Manage ${plan} preview plan`} onPress={() => router.push('/(tabs)/settings')} style={styles.planTouch}>
          <View style={styles.plan}><Text variant="caption" style={styles.planText}>{plan === 'pro' ? 'Pro' : 'Daily'}</Text></View>
        </Pressable>
        {usingDemo && <Text variant="caption" tone="muted">Demo data</Text>}
      </View>
      <View style={styles.heading}>
        <Text accessibilityRole="header" style={styles.title}>Your daily picks</Text>
        <Text variant="bodySmall" tone="secondary">{date}</Text>
      </View>
      <Image source={require('../../assets/images/matchday-stadium.png')} accessibilityLabel="An empty football stadium at sunrise" style={styles.hero} resizeMode="cover" />
      {error && !usingDemo && <View style={styles.notice}><Text variant="bodySmall" tone="danger">{error}</Text><Button label="Retry" compact variant="tertiary" onPress={() => reload()} /></View>}
      <DailyCombination />
      <CampaignSummary demo={usingDemo} campaign={campaign} />
      {error && usingDemo && <View style={styles.notice}>
        <Text variant="caption" tone="secondary">Preview mode · The API is unavailable. Picks, prices and campaign progress shown here are illustrative.</Text>
        <Button label="Reconnect" compact variant="tertiary" loading={loading} onPress={() => reload()} />
      </View>}
      <Text variant="caption" tone="muted" style={styles.disclaimer}>Predictions are estimates, not guarantees.</Text>
    </View>
  </Screen>;
}
const styles = StyleSheet.create({
  stack: { gap: space[16], paddingTop: space[8] },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: space[8], flexWrap: 'wrap' },
  brandName: { flex: 1 },
  planTouch: { minWidth: layout.touch, minHeight: layout.touch, justifyContent: 'center' },
  plan: { paddingVertical: space[4], paddingHorizontal: space[8], borderRadius: radius.input, backgroundColor: color.accent.primary, alignItems: 'center' },
  planText: { color: color.accent.onPrimary },
  heading: { gap: space[4] },
  title: { fontFamily: editorial.headingFamily, fontSize: editorial.headingSize, lineHeight: editorial.headingLine, fontWeight: '700', color: color.text.primary },
  hero: { width: '100%', height: editorial.heroHeight, borderRadius: radius.input },
  notice: { gap: space[8], padding: space[12], borderRadius: radius.input, backgroundColor: color.bg.elevated },
  disclaimer: { textAlign: 'center' },
});
