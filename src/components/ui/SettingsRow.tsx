import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { color, fontFamily, layout, space } from '@/src/theme/tokens';

type SettingsRowProps = {
  icon?: 'bookmark' | 'campaign' | 'globe' | 'clock' | 'crown';
  label: string;
  value?: string;
  valuePlacement?: 'end' | 'below';
  last?: boolean;
  selected?: boolean;
  accessory?: 'chevron' | 'check';
  onPress: () => void;
};

export function SettingsRow({
  icon,
  label,
  value,
  valuePlacement = 'end',
  last = false,
  selected = false,
  accessory = 'chevron',
  onPress,
}: SettingsRowProps) {
  const below = valuePlacement === 'below' && Boolean(value);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={value ? `${label}, ${value}` : label}
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.row, last && styles.last]}>
      {icon ? <Icon name={icon} color={color.text.primary} size={layout.iconControl} /> : null}
      <View style={styles.copy}>
        <Text variant="body" style={styles.label}>
          {label}
        </Text>
        {below ? (
          <Text variant="bodySmall" tone="secondary">
            {value}
          </Text>
        ) : null}
      </View>
      {!below && value ? (
        <Text variant="bodySmall" tone="muted" numberOfLines={1} style={styles.endValue}>
          {value}
        </Text>
      ) : null}
      {accessory === 'check' && selected ? (
        <Icon name="check" color={color.accent.primary} size={layout.iconControl} />
      ) : accessory === 'chevron' ? (
        <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    alignItems: 'center',
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    gap: space[12],
    minHeight: space[64],
    paddingVertical: space[12],
  },
  last: {
    borderBottomWidth: 0,
  },
  copy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  label: {
    fontFamily: fontFamily.semibold,
  },
  endValue: {
    maxWidth: 140,
    textAlign: 'right',
  },
});
