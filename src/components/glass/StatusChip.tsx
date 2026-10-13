import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, fontFamily, glass, radius, space } from '@/src/theme/tokens';

type StatusChipProps = {
  label: string;
  tone: 'good' | 'warn' | 'neutral';
};

/** Small pill for model status such as validated / unvalidated and value checks. */
export function StatusChip({ label, tone }: StatusChipProps) {
  return (
    <View style={[styles.chip, tone === 'good' && styles.good, tone === 'warn' && styles.warn]}>
      <Text
        numberOfLines={3}
        style={[
          styles.text,
          tone === 'good' && { color: color.accent.primary },
          tone === 'warn' && { color: color.status.warning },
        ]}>
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    alignSelf: 'flex-start',
    flexShrink: 1,
    maxWidth: '100%',
    backgroundColor: glass.fill,
    borderRadius: radius.pill,
    paddingHorizontal: space[8],
    paddingVertical: space[4],
  },
  good: { backgroundColor: color.accent.subtle },
  warn: { backgroundColor: color.status.warningSubtle },
  text: { color: color.text.secondary, fontFamily: fontFamily.semibold, fontSize: 12, lineHeight: 16 },
});
