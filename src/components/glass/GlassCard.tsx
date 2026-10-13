import type { ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { glass, radius, space } from '@/src/theme/tokens';

type GlassCardProps = {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
  padded?: boolean;
  strong?: boolean;
};

/** Rounded translucent card with a soft border; the base surface of the dark direction. */
export function GlassCard({ children, style, padded = true, strong = false }: GlassCardProps) {
  return (
    <View style={[styles.card, strong && styles.strong, padded && styles.padded, style]}>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: glass.fill,
    borderColor: glass.border,
    borderRadius: radius.card + 4,
    borderWidth: 1,
    overflow: 'hidden',
  },
  strong: { backgroundColor: glass.fillStrong },
  padded: { padding: space[16] },
});
