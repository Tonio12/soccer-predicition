import { useEffect, useRef } from 'react';
import { Animated, StyleSheet, View, type ViewStyle } from 'react-native';

import { color, layout, radius, space } from '@/src/theme/tokens';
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
      <View style={styles.row}>
        <Skeleton width={layout.crestCard} height={layout.crestCard * 2 + space[8]} />
        <View style={styles.names}>
          <Skeleton width="70%" height={16} />
          <Skeleton width="55%" height={16} />
        </View>
        <Skeleton width={space[24]} height={space[40]} />
      </View>
      <Skeleton width="80%" height={12} />
    </View>
  );
}

export function CampaignCardSkeleton() {
  return (
    <View style={styles.panel}>
      <Skeleton width="55%" height={20} />
      <Skeleton width="35%" height={12} />
      <View style={styles.row}>
        <Skeleton width={space[40]} height={space[40]} />
        <Skeleton width={space[40]} height={space[40]} />
        <Skeleton width={space[40]} height={space[40]} />
      </View>
      <Skeleton width="100%" height={space[48]} />
      <Skeleton width="100%" height={space[48]} />
    </View>
  );
}

const styles = StyleSheet.create({
  block: {
    backgroundColor: color.bg.elevated,
    borderRadius: radius.input,
  },
  card: {
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: space[8],
    paddingVertical: space[12],
  },
  panel: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: StyleSheet.hairlineWidth,
    gap: space[12],
    padding: space[16],
  },
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  names: {
    flex: 1,
    gap: space[8],
  },
});
