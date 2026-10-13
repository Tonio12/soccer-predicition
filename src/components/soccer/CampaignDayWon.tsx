import { useEffect, useMemo, useState } from 'react';
import { Modal, Platform, Pressable, StyleSheet, View } from 'react-native';
import { createPortal } from 'react-dom';
import Animated, {
  Easing,
  FadeIn,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Burst } from '@/src/components/celebrate/Burst';
import { CountUp } from '@/src/components/celebrate/CountUp';
import { Crest } from '@/src/components/ui/Crest';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import {
  campaignDays,
  campaignTitle,
  combinedOdds,
  dayIsWon,
  parseFixture,
} from '@/src/lib/campaign';
import { useReducedMotion } from '@/src/lib/reducedMotion';
import { useCatalog } from '@/src/store/catalog';
import { color, glass, layout, radius, space, zIndex } from '@/src/theme/tokens';
import type { Campaign, CampaignDay } from '@/src/types/football';

type CampaignDayWonProps = {
  campaign: Campaign;
  day: CampaignDay;
  visible?: boolean;
  onDone: () => void;
};

const TROPHY = layout.celebrateMark;
const CREST_LIMIT = 4;

/**
 * Win celebration. A day win springs a trophy in, bursts confetti, counts the combined
 * odds up and fills the campaign track. Finishing every day of the campaign runs the same
 * sequence longer with repeated bursts. Reduced motion shows the result with no particles
 * and no count-up.
 */
export function CampaignDayWon({ campaign, day, visible = true, onDone }: CampaignDayWonProps) {
  const reduced = useReducedMotion();
  const insets = useSafeAreaInsets();
  const { getBundle } = useCatalog();
  const combined = combinedOdds(day);
  const days = campaignDays(campaign);
  const wonDays = days.filter((item) => dayIsWon(item.status)).length;
  const wholeCampaign = days.length > 0 && wonDays === days.length;
  const [round, setRound] = useState(0);

  const trophy = useSharedValue(reduced ? 1 : 0);
  const glow = useSharedValue(reduced ? 0.6 : 0);
  const fill = useSharedValue(reduced ? wonDays : Math.max(0, wonDays - 1));

  useEffect(() => {
    if (!visible || reduced) {
      trophy.value = 1;
      fill.value = wonDays;
      return undefined;
    }
    trophy.value = 0;
    glow.value = 0;
    trophy.value = withDelay(180, withSpring(1, { damping: 7, stiffness: 160 }));
    glow.value = withDelay(
      180,
      withTiming(1, { duration: wholeCampaign ? 1600 : 900, easing: Easing.out(Easing.quad) }),
    );
    fill.value = Math.max(0, wonDays - 1);
    fill.value = withDelay(900, withTiming(wonDays, { duration: 700, easing: Easing.out(Easing.cubic) }));
    // A whole-campaign win keeps bursting for a few seconds.
    const timers = wholeCampaign
      ? [1100, 2300, 3500].map((ms) => setTimeout(() => setRound((value) => value + 1), ms))
      : [];
    return () => timers.forEach(clearTimeout);
  }, [visible, reduced, wholeCampaign, wonDays, trophy, glow, fill]);

  const trophyStyle = useAnimatedStyle(() => ({
    transform: [{ scale: 0.3 + 0.7 * trophy.value }, { rotate: `${(1 - trophy.value) * -18}deg` }],
    opacity: Math.min(1, trophy.value * 2),
  }));
  const glowStyle = useAnimatedStyle(() => ({
    opacity: glow.value * 0.9,
    transform: [{ scale: 0.8 + glow.value * (wholeCampaign ? 1.5 : 1.0) }],
  }));

  const landing = useMemo(() => day.legs.slice(0, CREST_LIMIT), [day.legs]);
  const title = wholeCampaign ? 'Campaign complete' : `Day ${day.dayIndex} won`;
  const oddsLabel =
    combined != null ? `Combined decimal odds ${combined.toFixed(2)}` : campaignTitle(campaign);

  const body = (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${oddsLabel}. Dismiss`}
      accessibilityLiveRegion="polite"
      onPress={onDone}
      style={[
        styles.frame,
        { paddingTop: insets.top + space[24], paddingBottom: insets.bottom + space[24] },
      ]}>
      <Animated.View entering={FadeIn.duration(reduced ? 0 : 220)} pointerEvents="none" style={styles.backdrop} />
      <View style={styles.stage}>
        <View style={styles.trophyWrap}>
          <Animated.View pointerEvents="none" style={[styles.glow, glowStyle]} />
          <Burst
            playKey={`${campaign.id}-${day.dayIndex}-${round}`}
            count={wholeCampaign ? 64 : 42}
            radius={wholeCampaign ? 220 : 160}
            delay={wholeCampaign && round > 0 ? 0 : 260}
          />
          <Animated.View style={[styles.trophy, trophyStyle]}>
            <Icon name={wholeCampaign ? 'trophy' : 'successFilled'} color={color.accent.primary} size={56} />
          </Animated.View>
        </View>

        <View style={styles.crests}>
          {landing.map((leg, index) => {
            const bundle = getBundle(leg.matchId);
            const parsed = parseFixture(leg.label);
            return (
              <Animated.View
                key={`${leg.matchId}-${leg.dayIndex}`}
                entering={FadeIn.delay(reduced ? 0 : 500 + index * 120).duration(reduced ? 0 : 260)}
                style={styles.crestPair}>
                <Crest name={bundle?.match.home.name ?? parsed.home} uri={bundle?.match.home.crestUrl} size={layout.crestCard} />
                <View style={styles.crestAway}>
                  <Crest name={bundle?.match.away.name ?? parsed.away} uri={bundle?.match.away.crestUrl} size={layout.crestCard} />
                </View>
              </Animated.View>
            );
          })}
        </View>

        <Text accessibilityRole="header" variant="h1" style={styles.center}>
          {title}
        </Text>
        {combined != null ? (
          <CountUp
            to={combined}
            delay={reduced ? 0 : 450}
            playKey={`${campaign.id}-${day.dayIndex}`}
            variant="display"
            tone="accent"
            style={styles.center}
            accessibilityLabel={oddsLabel}
          />
        ) : null}

        <TrackFill total={days.length} won={wonDays} progress={fill} />

        <Text variant="bodySmall" tone="secondary" style={styles.center}>
          {wholeCampaign
            ? 'Every day of this campaign settled as a win. Past results are not a promise about the next campaign.'
            : 'All legs settled. The next day is a new combination, not a guarantee.'}
        </Text>
        <Text variant="caption" tone="muted" style={styles.center}>
          Tap anywhere to continue
        </Text>
      </View>
    </Pressable>
  );

  if (Platform.OS === 'web' && typeof document !== 'undefined') {
    return createPortal(<View style={styles.webLayer}>{body}</View>, document.body);
  }

  return (
    <Modal
      visible={visible}
      transparent
      animationType="none"
      presentationStyle="overFullScreen"
      statusBarTranslucent
      onRequestClose={onDone}
      accessibilityViewIsModal>
      {body}
    </Modal>
  );
}

/** One segment per campaign day; won segments fill mint as the sequence reaches them. */
function TrackFill({ total, won, progress }: { total: number; won: number; progress: ReturnType<typeof useSharedValue<number>> }) {
  const segments = Math.min(Math.max(total, 1), 30);
  return (
    <View style={styles.track} accessibilityLabel={`${won} of ${total} days won`} accessible>
      {Array.from({ length: segments }, (_, index) => (
        <Segment key={index} index={index} progress={progress} />
      ))}
    </View>
  );
}

function Segment({ index, progress }: { index: number; progress: ReturnType<typeof useSharedValue<number>> }) {
  const style = useAnimatedStyle(() => ({
    width: `${Math.max(0, Math.min(1, progress.value - index)) * 100}%` as `${number}%`,
  }));
  return (
    <View style={styles.segment}>
      <Animated.View style={[styles.segmentFill, style]} />
    </View>
  );
}

const styles = StyleSheet.create({
  webLayer: { bottom: 0, left: 0, position: 'fixed' as const, right: 0, top: 0, zIndex: 80 },
  frame: {
    alignItems: 'center',
    flex: 1,
    height: '100%',
    justifyContent: 'center',
    paddingHorizontal: space[24],
    zIndex: zIndex.dialog,
  },
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: glass.scrim },
  stage: { alignItems: 'center', gap: space[16], maxWidth: 380, width: '100%' },
  trophyWrap: { alignItems: 'center', height: TROPHY + space[32], justifyContent: 'center', width: TROPHY + space[32] },
  glow: {
    backgroundColor: glass.win,
    borderRadius: radius.pill,
    height: TROPHY + space[24],
    position: 'absolute',
    width: TROPHY + space[24],
  },
  trophy: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.accent.primary,
    borderRadius: radius.pill,
    borderWidth: 3,
    height: TROPHY,
    justifyContent: 'center',
    width: TROPHY,
  },
  crests: { flexDirection: 'row', flexWrap: 'wrap', gap: space[12], justifyContent: 'center' },
  crestPair: { alignItems: 'center' },
  crestAway: { marginTop: -space[12] },
  center: { textAlign: 'center' },
  track: { flexDirection: 'row', gap: space[4], width: '100%' },
  segment: {
    backgroundColor: glass.fillStrong,
    borderRadius: radius.pill,
    flex: 1,
    height: 8,
    overflow: 'hidden',
  },
  segmentFill: { backgroundColor: color.accent.primary, borderRadius: radius.pill, height: 8 },
});
