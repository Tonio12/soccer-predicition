import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { PickCard } from '@/src/components/board/PickCard';
import { SlipCard } from '@/src/components/board/SlipCard';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { SectionHeader } from '@/src/components/glass/SectionHeader';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { CampaignSummary } from '@/src/components/soccer/CampaignSummary';
import { Button } from '@/src/components/ui/Button';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { useBoard } from '@/src/hooks/useBoard';
import { isLiveCampaign } from '@/src/lib/campaign';
import { useUnseenCampaignWin } from '@/src/lib/campaignCelebrate';
import { formatAgo } from '@/src/lib/catalogStore';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';

const HOME_PICKS = 6;

export default function HomeScreen() {
  const router = useRouter();
  const { campaign, usingDemo, loading: catalogLoading, refresh: refreshCatalog } = useCatalog();
  const { timeZone } = useSettings();
  const { board, loading, failed, refresh: refreshBoard } = useBoard();
  const { win, dismiss } = useUnseenCampaignWin(
    campaign && isLiveCampaign(campaign) ? [campaign] : [],
  );
  const date = new Intl.DateTimeFormat('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
    timeZone,
  }).format(new Date());
  const updated = board ? formatAgo(board.generatedAt) : null;
  const slips = board?.slips ?? [];

  return (
    <Screen
      showDemoBanner={usingDemo}
      maxWidth={editorial.columnMax}
      onRefresh={async () => {
        await Promise.all([refreshBoard(), refreshCatalog()]);
      }}>
      {win ? <CampaignDayWon campaign={win.campaign} day={win.day} onDone={dismiss} /> : null}
      <View style={styles.stack}>
        <View style={styles.headerRow}>
          <View style={styles.flex}>
            <Text variant="caption" tone="muted" style={styles.eyebrow}>
              {date.toUpperCase()}
            </Text>
            <Text accessibilityRole="header" style={styles.brand}>
              Today
            </Text>
            {updated ? (
              <Text variant="caption" tone="muted">
                Updated {updated}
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

        {loading ? (
          <GlassCard>
            <Text tone="secondary">Loading today's picks…</Text>
          </GlassCard>
        ) : failed ? (
          <GlassCard>
            <Text tone="warning">Today's picks didn't load.</Text>
            <Button label="Try again" variant="secondary" onPress={() => refreshBoard()} />
          </GlassCard>
        ) : board ? (
          <>
            <Text variant="bodySmall" tone="secondary">
              {board.matchesWithPrice} of {board.matches} matches in the next {board.windowHours}{' '}
              hours have a bookmaker price.
              {board.pricesStale ? ' Prices are out of date; they refresh automatically.' : ''}
            </Text>

            <View style={styles.section}>
              <SectionHeader title="Ready-made slips" />
              {slips.some((slip) => slip.legs?.length) ? (
                slips.map((slip) => <SlipCard key={slip.name} slip={slip} />)
              ) : (
                <GlassCard>
                  <Text tone="secondary">
                    {slips[0]?.reason ??
                      'No combination can be formed from the matches priced right now.'}
                  </Text>
                </GlassCard>
              )}
            </View>

            <View style={styles.section}>
              <SectionHeader
                title="Best pick per match"
                onAction={() => router.push('/(tabs)/matches')}
              />
              {board.picks.length === 0 ? (
                <GlassCard>
                  <Text tone="secondary">
                    No match has a usable price yet. Prices are read automatically every few
                    minutes for matches kicking off soon.
                  </Text>
                </GlassCard>
              ) : (
                board.picks
                  .slice(0, HOME_PICKS)
                  .map((pick, index) => (
                    <PickCard key={pick.match_id} pick={pick} timeZone={timeZone} rank={index + 1} />
                  ))
              )}
            </View>
            <Text variant="caption" tone="muted" style={styles.note}>
              {board.note}
            </Text>
          </>
        ) : null}

        <View style={styles.section}>
          <SectionHeader title="Your campaign" onAction={() => router.push('/(tabs)/campaigns')} />
          <GlassCard>
            <CampaignSummary
              demo={usingDemo}
              campaign={campaign}
              loading={catalogLoading && !campaign}
              compact
            />
          </GlassCard>
        </View>

        <Text variant="caption" tone="muted" style={styles.note}>
          Predictions are estimates, not guarantees.
        </Text>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  stack: { gap: space[16], paddingTop: space[8] },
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
  section: { gap: space[12] },
  note: { textAlign: 'center' },
});
