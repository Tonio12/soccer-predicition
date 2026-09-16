import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';
import { Text } from '../ui/Text';
import { Button } from '../ui/Button';
import { Crest } from '../ui/Crest';
import { Icon } from '../ui/Icon';
import { SaveButton } from './SaveButton';
import { color, editorial, fontFamily, layout, radius, space } from '../../theme/tokens';
import { useCatalog } from '../../store/catalog';
import { useSaved } from '../../store/saved';
import { useSettings } from '../../store/settings';
import { formatKickoff, todayKey } from '../../lib/datetime';
import { combinationHeading, marketTitle, resolveCombination, selectionLabel } from '../../lib/combination';

export function DailyCombination({ expanded = false }: { expanded?: boolean }) {
  const router = useRouter();
  const { bundles, stakeDouble, campaign, loading, error, reload, usingDemo } = useCatalog();
  const { timeZone } = useSettings();
  const { isSaved, toggleSaved } = useSaved();
  const combination = resolveCombination(stakeDouble, bundles);
  const heading = combinationHeading(stakeDouble?.dayKey, timeZone, stakeDouble?.status);
  const lookingAhead = Boolean(stakeDouble?.dayKey && stakeDouble.dayKey > todayKey(timeZone));
  const dayIndex = stakeDouble?.campaignDayIndex;
  const dayCount = stakeDouble?.campaignDays;

  const unreachable = Boolean(error) && !loading && !campaign && bundles.length === 0;

  if (!combination) return (
    <View style={styles.card}>
      <View style={styles.section}>
        <Text variant="h2">
          {loading ? 'Loading today' : unreachable ? 'Nothing loaded yet' : campaign ? heading : 'No campaign yet'}
        </Text>
        <Text tone="secondary">
          {loading
            ? 'Finding selections…'
            : unreachable
              ? 'The prediction service didn’t answer, so no saved campaign or prices are on screen.'
              : !campaign
                ? 'Create a campaign to build a daily combination from bookmaker prices.'
                : lookingAhead
                  ? 'Tomorrow’s combination is building from that day’s bookmaker prices.'
                  : stakeDouble?.status === 'complete'
                    ? 'This day’s fixtures have finished.'
                    : 'No eligible combination yet for this day.'}
        </Text>
        <Text variant="bodySmall" tone="secondary">
          {loading
            ? 'Loading the latest catalog and market prices. A fresh start collects fixtures and prices first, so this can take a moment.'
            : unreachable
              ? 'Your campaigns are stored on the server and reappear once it responds.'
              : !campaign
                ? 'Choose a combined-odds target and how many days to run. Today and tomorrow stay open so the next slip can fill from live bookmaker prices.'
                : lookingAhead
                  ? `Day ${dayIndex ?? 2} of ${dayCount ?? campaign.days} is available from tomorrow’s fixtures and prices.`
                  : 'A combination appears when enough remaining matches have bookmaker prices that multiply near your target.'}
        </Text>
        {loading ? null : unreachable ? (
          <Button label="Try again" onPress={() => reload()} />
        ) : (
          <Button
            label={campaign ? 'Explore picks' : 'Create campaign'}
            onPress={() => router.push(campaign ? '/(tabs)/matches' : '/(tabs)/campaigns')}
          />
        )}
      </View>
    </View>
  );

  const markets = new Set(combination.legs.map(({ leg }) => leg.market)).size;
  return (
    <View style={styles.card}>
      <View style={styles.summary}>
        <View style={styles.summaryCopy}>
          <Text variant="h3">{heading}</Text>
          <Text variant="bodySmall" tone="secondary">
            {combination.legs.length} matches · {markets} markets
            {dayIndex && dayCount ? ` · Day ${dayIndex} of ${dayCount}` : ''}
          </Text>
          <Text variant="caption" tone="muted">{combination.book} · Target {Number.isFinite(combination.targetOdds) ? combination.targetOdds.toFixed(2) : '—'}</Text>
        </View>
        <View style={styles.total}>
          <Text variant="caption" tone="secondary">Combined odds</Text>
          <Text variant="score" tone="accent" accessibilityLabel={`Combined decimal odds ${combination.combinedOdds.toFixed(2)}`}>{combination.combinedOdds.toFixed(2)}</Text>
        </View>
      </View>
      {combination.legs.map(({ leg, bundle }) => {
        const { match } = bundle;
        const market = bundle.markets?.find((item) => item.market === leg.market && item.label.split(' · ')[0] === leg.label.split(' · ')[0]);
        const probability = leg.modelP;
        return (
          <View key={leg.matchId} style={styles.selection}>
            <View style={styles.fixture}>
              <View style={styles.crests}>
                <Crest name={match.home.name} uri={match.home.crestUrl} size={editorial.crestSize} />
                <Crest name={match.away.name} uri={match.away.crestUrl} size={editorial.crestSize} />
              </View>
              <Pressable accessibilityRole="link" accessibilityLabel={`Analyze ${match.home.name} versus ${match.away.name}`} onPress={() => router.push(`/match/${match.id}`)} style={styles.fixtureLink}>
                <Text variant="label">{match.home.name} v {match.away.name}</Text>
                <Text variant="caption" tone="secondary">{match.competition.name} · {formatKickoff(match.kickoffUtc, timeZone)}</Text>
              </Pressable>
              <SaveButton saved={isSaved(match.id)} homeName={match.home.name} awayName={match.away.name} onToggle={() => toggleSaved(match.id, `${match.home.name} vs ${match.away.name}`)} />
            </View>
            <Pressable accessibilityRole="link" accessibilityLabel={`View analysis: ${selectionLabel(leg)}, decimal odds ${leg.odds.toFixed(2)}`} onPress={() => router.push(`/match/${match.id}`)} style={({ pressed }) => [styles.marketLink, pressed && styles.pressed]}>
              <View style={styles.marketCopy}>
                <Text variant="caption" tone="accent" style={styles.category}>{marketTitle(leg.market)}</Text>
                <Text style={styles.marketName}>{selectionLabel(leg)}</Text>
                <Text variant="caption" tone="secondary">{probability != null && Number.isFinite(probability) && probability >= 0 && probability <= 1 ? `Model probability ${Math.round(probability * 100)}%` : 'Model probability unavailable'}{leg.evidence ? ` · ${leg.evidence}` : ''}</Text>
              </View>
              <View style={styles.price}>
                <Text variant="h3" tone="accent" style={styles.tabular}>{leg.odds.toFixed(2)}</Text>
                <Icon name="chevron" size={layout.iconControl} color={color.accent.primary} />
              </View>
            </Pressable>
            {expanded && <View style={styles.evidence}>
              <Text variant="label">Behind the selection</Text>
              {market?.factors.length ? market.factors.map((factor) => <Text key={factor.label} variant="bodySmall" tone="secondary">{factor.explanation}</Text>) : <Text variant="bodySmall" tone="secondary">Open the match for available historical statistics and model inputs.</Text>}
            </View>}
          </View>
        );
      })}
      <View style={styles.footer}>
        <View style={styles.info}>
          <Icon name="alert" color={color.text.secondary} size={layout.iconControl} />
          <Text variant="caption" tone="secondary" style={styles.flex}>{usingDemo ? 'Illustrative prices and statistics · Demo data' : 'Quoted prices can change. Review the match data before following a selection.'}</Text>
        </View>
        {!expanded && <Button label="View combination" icon={<Icon name="arrow" color={color.accent.onPrimary} />} onPress={() => router.push('/combination')} />}
        <Text variant="caption" tone="muted" style={styles.center}>All selections must win. Void selections follow the provider’s rules.</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: color.bg.surface, borderRadius: radius.card, overflow: 'hidden', borderColor: color.border.subtle, borderWidth: StyleSheet.hairlineWidth },
  section: { padding: space[20], gap: space[12] },
  summary: { padding: space[16], flexDirection: 'row', alignItems: 'center', gap: space[12], flexWrap: 'wrap' },
  summaryCopy: { flex: 1, minWidth: 160, gap: space[4] },
  total: { alignItems: 'flex-end' },
  selection: { padding: space[12], borderTopWidth: StyleSheet.hairlineWidth, borderColor: color.border.subtle, gap: space[8] },
  fixture: { flexDirection: 'row', alignItems: 'center', gap: space[8] },
  crests: { flexDirection: 'row', gap: space[4] },
  fixtureLink: { flex: 1, minWidth: 0, minHeight: layout.touch, justifyContent: 'center', gap: space[4] },
  marketLink: { flexDirection: 'row', alignItems: 'center', gap: space[8], minHeight: layout.touch, paddingVertical: space[4], borderRadius: radius.input },
  marketCopy: { flex: 1, gap: space[4], minWidth: 0 },
  marketName: { fontWeight: '600', fontFamily: fontFamily.semibold },
  category: { textTransform: 'uppercase', letterSpacing: 1 },
  price: { flexDirection: 'row', alignItems: 'center', gap: space[4], borderRadius: radius.input, backgroundColor: color.accent.subtle, padding: space[8] },
  tabular: { fontVariant: ['tabular-nums'] },
  footer: { padding: space[12], gap: space[8], borderTopWidth: StyleSheet.hairlineWidth, borderColor: color.border.subtle },
  info: { flexDirection: 'row', alignItems: 'center', gap: space[8] },
  flex: { flex: 1 },
  center: { textAlign: 'center' },
  pressed: { backgroundColor: color.bg.elevated },
  evidence: { backgroundColor: color.bg.canvas, borderRadius: radius.input, padding: space[12], gap: space[8] },
});
