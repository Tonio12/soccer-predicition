import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { Burst } from '@/src/components/celebrate/Burst';
import { Icon } from '@/src/components/ui/Icon';
import { useReducedMotion } from '@/src/lib/reducedMotion';
import { color, glass, layout, radius } from '@/src/theme/tokens';

/**
 * Leg-won mark: the tick springs in, a small burst flies out, and a glow fades behind the row.
 * Under reduced motion it is a static tick with no burst or glow.
 */
export function TickPop({ playKey = 0 }: { playKey?: number | string }) {
  const reduced = useReducedMotion();
  const pop = useSharedValue(reduced ? 1 : 0);
  const glow = useSharedValue(0);

  useEffect(() => {
    if (reduced) {
      pop.value = 1;
      return;
    }
    pop.value = 0;
    pop.value = withDelay(80, withSpring(1, { damping: 8, stiffness: 220 }));
    glow.value = withSequence(
      withTiming(1, { duration: 220, easing: Easing.out(Easing.quad) }),
      withTiming(0, { duration: 900, easing: Easing.in(Easing.quad) }),
    );
  }, [playKey, reduced, pop, glow]);

  const tick = useAnimatedStyle(() => ({ transform: [{ scale: pop.value }] }));
  const halo = useAnimatedStyle(() => ({
    opacity: glow.value,
    transform: [{ scale: 1 + glow.value * 0.6 }],
  }));

  return (
    <View style={styles.wrap} accessibilityLabel="Leg won" accessible>
      <Animated.View pointerEvents="none" style={[styles.halo, halo]} />
      <Burst playKey={playKey} count={10} radius={34} duration={650} delay={80} />
      <Animated.View style={[styles.tick, tick]}>
        <Icon name="check" color={color.accent.onPrimary} size={layout.iconControl - 4} />
      </Animated.View>
    </View>
  );
}

const SIZE = 24;

const styles = StyleSheet.create({
  wrap: { alignItems: 'center', height: SIZE, justifyContent: 'center', width: SIZE },
  halo: {
    backgroundColor: glass.win,
    borderRadius: radius.pill,
    height: SIZE,
    position: 'absolute',
    width: SIZE,
  },
  tick: {
    alignItems: 'center',
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    height: SIZE,
    justifyContent: 'center',
    width: SIZE,
  },
});
