import { Pressable, StyleSheet } from 'react-native';

import { color, layout, radius, space } from '@/src/theme/tokens';

import { Icon } from './Icon';

import { Text } from './Text';

type FilterChipProps = {
  label: string;
  selected?: boolean;
  onPress: () => void;
  accessibilityLabel?: string;
};

export function FilterChip({ label, selected = false, onPress, accessibilityLabel }: FilterChipProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, selected && styles.selected]}>
      {selected ? (
        <Icon name="check" color={color.accent.primary} size={layout.iconControl} />
      ) : null}
      <Text variant="label" tone={selected ? 'accent' : 'primary'}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  chip: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.border.control,
    borderRadius: radius.pill,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingHorizontal: space[16],
    paddingVertical: space[8],
  },
  selected: {
    backgroundColor: color.accent.subtle,
    borderColor: color.accent.primary,
    borderWidth: 2,
  },
});
