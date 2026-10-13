import { Pressable, StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { color, editorial, layout, space } from '@/src/theme/tokens';

type SectionHeaderProps = {
  title: string;
  actionLabel?: string;
  onAction?: () => void;
};

export function SectionHeader({ title, actionLabel = 'See all', onAction }: SectionHeaderProps) {
  return (
    <View style={styles.row}>
      <Text accessibilityRole="header" style={styles.title}>
        {title}
      </Text>
      {onAction ? (
        <Pressable
          accessibilityRole="link"
          accessibilityLabel={`${actionLabel}: ${title}`}
          onPress={onAction}
          style={styles.action}>
          <Text variant="label" tone="accent">
            {actionLabel}
          </Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { alignItems: 'center', flexDirection: 'row', gap: space[12] },
  title: {
    flex: 1,
    fontFamily: editorial.headingFamily,
    fontSize: 24,
    lineHeight: 30,
    color: color.text.primary,
  },
  action: { alignItems: 'center', justifyContent: 'center', minHeight: layout.touch, paddingHorizontal: space[8] },
});
