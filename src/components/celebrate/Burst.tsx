import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withTiming,
} from 'react-native-reanimated';

import { useReducedMotion } from '@/src/lib/reducedMotion';
import { color } from '@/src/theme/tokens';

const PALETTE = [
  color.accent.primary,
  color.status.warning,
  color.status.info,
  color.chart.draw,
  color.text.primary,
];

/** Deterministic spread so a replay looks the same and renders are pure. */
function unit(seed: number): number {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

type BurstProps = {
  /** Change this value to fire the burst again. */
  playKey: number | string;
  count?: number;
  radius?: number;
  duration?: number;
  delay?: number;
};

function Particle({
  index,
  playKey,
  radius,
  duration,
  delay,
}: {
  index: number;
  playKey: number | string;
  radius: number;
  duration: number;
  delay: number;
}) {
  const progress = useSharedValue(0);
  const angle = unit(index + 1) * Math.PI * 2;
  const distance = radius * (0.45 + unit(index + 101) * 0.55);
  const size = 6 + Math.round(unit(index + 201) * 6);
  const spin = (unit(index + 301) - 0.5) * 720;
  const tint = PALETTE[index % PALETTE.length];
  const round = index % 3 === 0;

  useEffect(() => {
    progress.value = 0;
    progress.value = withDelay(
      delay + Math.round(unit(index + 401) * 120),
      withTiming(1, { duration, easing: Easing.out(Easing.cubic) }),
    );
  }, [playKey, progress, delay, duration, index]);

  const style = useAnimatedStyle(() => ({
    opacity: progress.value < 0.7 ? 1 : 1 - (progress.value - 0.7) / 0.3,
    transform: [
      { translateX: Math.cos(angle) * distance * progress.value },
      // Gravity pulls particles down as they fly out.
      { translateY: Math.sin(angle) * distance * progress.value + 70 * progress.value * progress.value },
      { rotate: `${spin * progress.value}deg` },
      { scale: 0.4 + 0.6 * Math.min(1, progress.value * 3) },
    ],
  }));

  return (
    <Animated.View
      style={[
        styles.particle,
        { backgroundColor: tint, borderRadius: round ? size : 2, height: size, width: round ? size : size * 1.6 },
        style,
      ]}
    />
  );
}

/** Confetti burst from the centre of its box. Renders nothing under reduced motion. */
export function Burst({ playKey, count = 36, radius = 150, duration = 1100, delay = 0 }: BurstProps) {
  const reduced = useReducedMotion();
  if (reduced) return null;
  return (
    <View pointerEvents="none" style={styles.origin} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {Array.from({ length: count }, (_, index) => (
        <Particle key={index} index={index} playKey={playKey} radius={radius} duration={duration} delay={delay} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  origin: { alignItems: 'center', height: 0, justifyContent: 'center', width: 0 },
  particle: { position: 'absolute' },
});
