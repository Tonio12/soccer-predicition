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

export function CombinationSkeleton({ expanded = false }: { expanded?: boolean }) {
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel="Loading today’s combination"
      accessibilityState={{ busy: true }}
      style={expanded ? styles.panel : styles.combination}>
      <View style={styles.heading}>
        <View style={styles.names}>
          <Skeleton width="58%" height={22} />
          <Skeleton width="36%" height={14} />
        </View>
        <View style={styles.odds}>
          <Skeleton width={72} height={12} />
          <Skeleton width={56} height={32} />
        </View>
      </View>
      <CombinationLegSkeleton />
      <CombinationLegSkeleton />
      <Skeleton width="100%" height={layout.buttonHeight} style={styles.button} />
    </View>
  );
}

function CombinationLegSkeleton() {
  return (
    <View style={styles.leg}>
      <View style={styles.crests}>
        <Skeleton
          width={layout.crestCard}
          height={layout.crestCard}
          style={styles.crest}
        />
        <Skeleton
          width={layout.crestCard}
          height={layout.crestCard}
          style={styles.crest}
        />
      </View>
      <View style={styles.names}>
        <Skeleton width="78%" height={16} />
        <Skeleton width="52%" height={14} />
        <Skeleton width="40%" height={12} />
      </View>
      <Skeleton width={space[48]} height={space[32]} />
    </View>
  );
}

export function CampaignSummarySkeleton({ compact = false }: { compact?: boolean }) {
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel="Loading your campaign"
      accessibilityState={{ busy: true }}
      style={compact ? styles.summaryCompact : styles.summary}>
      <View style={styles.row}>
        <Skeleton
          width={layout.iconNav}
          height={layout.iconNav}
          style={styles.crest}
        />
        <View style={styles.names}>
          <Skeleton width="48%" height={18} />
          <Skeleton width="70%" height={14} />
        </View>
      </View>
      {compact ? null : (
        <View style={styles.row}>
          <Skeleton width={space[32]} height={space[32]} style={styles.crest} />
          <Skeleton width={space[32]} height={space[32]} style={styles.crest} />
          <Skeleton width={space[32]} height={space[32]} style={styles.crest} />
          <Skeleton width={space[32]} height={space[32]} style={styles.crest} />
        </View>
      )}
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
  combination: {
    backgroundColor: color.bg.canvas,
    gap: space[12],
  },
  heading: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
  odds: {
    alignItems: 'flex-end',
    gap: space[4],
  },
  leg: {
    alignItems: 'center',
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    gap: space[8],
    paddingVertical: space[12],
  },
  crests: {
    gap: space[8],
  },
  crest: {
    borderRadius: radius.pill,
  },
  button: {
    borderRadius: radius.button,
  },
  summary: {
    backgroundColor: color.accent.subtle,
    borderRadius: radius.card,
    gap: space[12],
    minHeight: layout.touch,
    padding: space[16],
  },
  summaryCompact: {
    gap: space[12],
    minHeight: layout.touch,
  },
});
