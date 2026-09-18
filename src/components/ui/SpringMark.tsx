import { useEffect, useRef } from 'react';
import { Animated, type StyleProp, type ViewStyle } from 'react-native';

import { useReducedMotion } from '@/src/lib/reducedMotion';

type SpringMarkProps = {
  active: boolean;
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
};

/** Overshooting scale-in, the same spring language as a Flutter shared-element settle. */
export function SpringMark({ active, children, style }: SpringMarkProps) {
  const reduced = useReducedMotion();
  const scale = useRef(new Animated.Value(active && !reduced ? 0.42 : 1)).current;

  useEffect(() => {
    if (!active) {
      scale.setValue(1);
      return;
    }
    if (reduced) {
      scale.setValue(1);
      return;
    }
    scale.setValue(0.42);
    const animation = Animated.spring(scale, {
      toValue: 1,
      friction: 5,
      tension: 140,
      useNativeDriver: true,
    });
    animation.start();
    return () => animation.stop();
  }, [active, reduced, scale]);

  return <Animated.View style={[style, { transform: [{ scale }] }]}>{children}</Animated.View>;
}

type LandingProps = {
  delay?: number;
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
};

/** Topping-drop settle: rise, overshoot, land. */
export function Landing({ delay = 0, children, style }: LandingProps) {
  const reduced = useReducedMotion();
  const progress = useRef(new Animated.Value(reduced ? 1 : 0)).current;

  useEffect(() => {
    if (reduced) {
      progress.setValue(1);
      return;
    }
    progress.setValue(0);
    const animation = Animated.spring(progress, {
      toValue: 1,
      delay,
      friction: 6,
      tension: 150,
      useNativeDriver: true,
    });
    animation.start();
    return () => animation.stop();
  }, [delay, progress, reduced]);

  return (
    <Animated.View
      style={[
        style,
        {
          opacity: progress,
          transform: [
            {
              translateY: progress.interpolate({
                inputRange: [0, 1],
                outputRange: [18, 0],
              }),
            },
            {
              scale: progress.interpolate({
                inputRange: [0, 1],
                outputRange: [0.92, 1],
              }),
            },
          ],
        },
      ]}>
      {children}
    </Animated.View>
  );
}
