import { useEffect, useRef } from 'react';
import { Animated, StyleSheet, View, type ViewStyle } from 'react-native';

import { color, radius } from '@/src/theme/tokens';
import { useReducedMotion } from '@/src/lib/reducedMotion';

type SkeletonProps = {
  width?: number | `${number}%`;
  height?: number;
  style?: ViewStyle;
};

export function Skeleton({ width = '100%', height = 16, style }: SkeletonProps) {
  const reduced = useReducedMotion();
  const opacity = useRef(new Animated.Value(0.45)).current;

  useEffect(() => {
    if (reduced) return undefined;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 0.85, duration: 700, useNativeDriver: false }),
        Animated.timing(opacity, { toValue: 0.45, duration: 700, useNativeDriver: false }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [opacity, reduced]);

  return (
    <Animated.View
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.block, { width, height, opacity: reduced ? 0.5 : opacity }, style]}
    />
  );
}

export function MatchCardSkeleton() {
  return (
    <View style={styles.card}>
      <Skeleton width="40%" height={12} />
      <Skeleton width="80%" height={20} style={styles.gap} />
      <Skeleton width="60%" height={16} style={styles.gap} />
    </View>
  );
}

const styles = StyleSheet.create({
  block: {
    backgroundColor: color.bg.elevated,
    borderRadius: radius.input,
  },
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: 12,
    padding: 16,
  },
  gap: {
    marginTop: 8,
  },
});
