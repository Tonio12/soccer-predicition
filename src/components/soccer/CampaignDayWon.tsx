import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Animated,
  Easing,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  View,
} from 'react-native';
import { createPortal } from 'react-dom';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Crest } from '@/src/components/ui/Crest';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { campaignTitle, combinedOdds, parseFixture } from '@/src/lib/campaign';
import { useReducedMotion } from '@/src/lib/reducedMotion';
import { useCatalog } from '@/src/store/catalog';
import { color, layout, motion, radius, space, zIndex } from '@/src/theme/tokens';
import type { Campaign, CampaignDay, CampaignLeg, MatchBundle } from '@/src/types/football';

type CampaignDayWonProps = {
  campaign: Campaign;
  day: CampaignDay;
  visible?: boolean;
  onDone: () => void;
};

const RING = 78;
const TOPPING_LIMIT = 4;

/**
 * Pizza-bake motion on a soccer day: white canvas, outlined circular check,
 * then each leg lands around the plate. Type stays on the design-system scale.
 */
export function CampaignDayWon({
  campaign,
  day,
  visible = true,
  onDone,
}: CampaignDayWonProps) {
  const reduced = useReducedMotion();
  const [motionReady, setMotionReady] = useState(false);
  const insets = useSafeAreaInsets();
  const { getBundle } = useCatalog();
  const combined = combinedOdds(day);
  const backdrop = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  const plate = useRef(new Animated.Value(reduced ? 1 : 0.35)).current;
  const check = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  const copy = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  const toppings = useRef(new Animated.Value(reduced ? 1 : 0)).current;

  const landing = useMemo(
    () =>
      day.legs.slice(0, TOPPING_LIMIT).map((leg, index, list) => {
        const angle = (-90 + (index * 360) / Math.max(list.length, 1)) * (Math.PI / 180);
        return {
          leg,
          x: Math.cos(angle) * RING,
          y: Math.sin(angle) * RING,
        };
      }),
    [day.legs],
  );

  useEffect(() => {
    const timer = setTimeout(() => setMotionReady(true), 40);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!visible || !motionReady) return undefined;
    if (reduced) {
      return undefined;
    }

    backdrop.setValue(0);
    plate.setValue(0.35);
    check.setValue(0);
    copy.setValue(0);
    toppings.setValue(0);

    const sequence = Animated.sequence([
      Animated.timing(backdrop, {
        toValue: 1,
        duration: motion.selection,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.parallel([
        Animated.spring(plate, {
          toValue: 1,
          friction: 5,
          tension: 130,
          useNativeDriver: true,
        }),
        Animated.spring(check, {
          toValue: 1,
          friction: 5,
          tension: 150,
          delay: motion.stagger,
          useNativeDriver: true,
        }),
        Animated.spring(toppings, {
          toValue: 1,
          friction: 5,
          tension: 140,
          delay: motion.selection,
          useNativeDriver: true,
        }),
        Animated.timing(copy, {
          toValue: 1,
          duration: motion.sheet,
          delay: motion.selection + motion.stagger,
          easing: Easing.out(Easing.cubic),
          useNativeDriver: true,
        }),
      ]),
    ]);

    sequence.start();

    return () => {
      sequence.stop();
    };
  }, [backdrop, check, copy, motionReady, plate, reduced, toppings, visible]);

  const title = `Day ${day.dayIndex} won`;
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
      <Animated.View pointerEvents="none" style={[styles.backdrop, { opacity: backdrop }]} />
      <Animated.View pointerEvents="none" style={[styles.stage, { opacity: backdrop }]}>
        <View style={styles.plateWrap}>
          {landing.map((item, index) => (
            <Topping
              key={`${item.leg.matchId}-${item.leg.dayIndex}`}
              progress={toppings}
              index={index}
              x={item.x}
              y={item.y}
              leg={item.leg}
              getBundle={getBundle}
            />
          ))}
          <Animated.View
            style={[
              styles.plate,
              {
                transform: [
                  {
                    scale: plate.interpolate({
                      inputRange: [0.35, 1],
                      outputRange: [0.72, 1],
                    }),
                  },
                ],
              },
            ]}>
            <Animated.View style={{ transform: [{ scale: check }] }}>
              <Icon name="successFilled" color={color.accent.primary} size={layout.iconNav} />
            </Animated.View>
          </Animated.View>
        </View>
        <Animated.View
          style={{
            opacity: copy,
            transform: [
              {
                translateY: copy.interpolate({
                  inputRange: [0, 1],
                  outputRange: [12, 0],
                }),
              },
            ],
          }}>
          <View style={styles.copy}>
            <Text variant="h1" style={styles.center}>
              {title}
            </Text>
            {combined != null ? (
              <Text variant="score" tone="accent" style={styles.center} accessibilityLabel={oddsLabel}>
                {combined.toFixed(2)}
              </Text>
            ) : null}
            <Text variant="bodySmall" tone="secondary" style={styles.center}>
              All legs settled. The next day is a new combination, not a guarantee.
            </Text>
          </View>
        </Animated.View>
      </Animated.View>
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

function Topping({
  progress,
  index,
  x,
  y,
  leg,
  getBundle,
}: {
  progress: Animated.Value;
  index: number;
  x: number;
  y: number;
  leg: CampaignLeg;
  getBundle: (id: string) => MatchBundle | undefined;
}) {
  const bundle = getBundle(leg.matchId);
  const parsed = parseFixture(leg.label);
  const home = bundle?.match.home.name ?? parsed.home;
  const away = bundle?.match.away.name ?? parsed.away;
  const start = Math.min(0.15 * index, 0.45);
  return (
    <Animated.View
      style={[
        styles.topping,
        {
          opacity: progress.interpolate({
            inputRange: [start, Math.min(start + 0.35, 1)],
            outputRange: [0, 1],
            extrapolate: 'clamp',
          }),
          transform: [
            {
              translateX: progress.interpolate({
                inputRange: [start, 1],
                outputRange: [x * 1.55, x],
                extrapolate: 'clamp',
              }),
            },
            {
              translateY: progress.interpolate({
                inputRange: [start, 1],
                outputRange: [y * 1.55 - 20, y],
                extrapolate: 'clamp',
              }),
            },
            {
              scale: progress.interpolate({
                inputRange: [start, Math.min(start + 0.55, 1), 1],
                outputRange: [0.45, 1.12, 1],
                extrapolate: 'clamp',
              }),
            },
          ],
        },
      ]}>
      <Crest name={home} uri={bundle?.match.home.crestUrl} size={layout.crestCard} />
      <View style={styles.toppingAway}>
        <Crest name={away} uri={bundle?.match.away.crestUrl} size={layout.crestCard} />
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  webLayer: {
    bottom: 0,
    left: 0,
    position: 'fixed' as const,
    right: 0,
    top: 0,
    zIndex: 80,
  },
  frame: {
    alignItems: 'center',
    flex: 1,
    height: '100%',
    justifyContent: 'center',
    paddingHorizontal: space[24],
    zIndex: zIndex.dialog,
  },
  backdrop: {
    ...StyleSheet.absoluteFill,
    backgroundColor: color.bg.canvas,
  },
  stage: {
    alignItems: 'center',
    gap: space[24],
    maxWidth: 360,
    width: '100%',
  },
  plateWrap: {
    alignItems: 'center',
    height: layout.celebrateMark + space[64],
    justifyContent: 'center',
    overflow: 'visible',
    width: layout.celebrateMark + space[64],
  },
  plate: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.accent.primary,
    borderRadius: radius.pill,
    borderWidth: 3,
    height: layout.celebrateMark,
    justifyContent: 'center',
    width: layout.celebrateMark,
  },
  topping: {
    alignItems: 'center',
    position: 'absolute',
  },
  toppingAway: {
    marginTop: -space[12],
  },
  copy: {
    alignItems: 'center',
    gap: space[8],
  },
  center: {
    textAlign: 'center',
  },
});
