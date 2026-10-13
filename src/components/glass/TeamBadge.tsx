import { StyleSheet, View } from 'react-native';

import { Crest, shortCode } from '@/src/components/ui/Crest';
import { Text } from '@/src/components/ui/Text';
import { color, fontFamily, glass, radius, space } from '@/src/theme/tokens';

type TeamBadgeProps = { name: string; uri?: string; size?: number };

/** Round crest with the short club code in a pill underneath. */
export function TeamBadge({ name, uri, size = 48 }: TeamBadgeProps) {
  return (
    <View style={styles.wrap} accessibilityLabel={name}>
      <Crest name={name} uri={uri} size={size} />
      <View style={styles.pill}>
        <Text style={styles.code} numberOfLines={1}>
          {shortCode(name)}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: 'center', gap: space[8], width: 76 },
  pill: {
    backgroundColor: glass.fillStrong,
    borderRadius: radius.pill,
    paddingHorizontal: space[8],
    paddingVertical: space[4],
  },
  code: { color: color.text.primary, fontFamily: fontFamily.semibold, fontSize: 12, lineHeight: 16 },
});
