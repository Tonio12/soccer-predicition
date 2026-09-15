import { useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { Icon } from './Icon';

import { color, fontFamily, layout, radius, space, type } from '@/src/theme/tokens';

import { Text } from './Text';

type SearchFieldProps = {
  value: string;
  onChangeText: (value: string) => void;
  label?: string;
  placeholder?: string;
  compact?: boolean;
};

export function SearchField({
  value,
  onChangeText,
  label = 'Search matches',
  placeholder = 'Team or league, for example Arsenal',
  compact = false,
}: SearchFieldProps) {
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.wrap}>
      {compact ? null : <Text variant="label">{label}</Text>}
      <View style={[styles.fieldWrap, focused && styles.focused]}>
        <Icon name="search" color={color.text.muted} size={layout.iconControl} />
        <TextInput
          value={value}
          onChangeText={onChangeText}
          placeholder={placeholder}
          placeholderTextColor={color.text.muted}
          accessibilityLabel={label}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          style={styles.input}
          returnKeyType="search"
        />
        {value.length > 0 ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Clear search"
            hitSlop={8}
            onPress={() => onChangeText('')}
            style={styles.clear}>
            <Icon name="close" color={color.text.primary} size={layout.iconControl} />
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  fieldWrap: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.border.control,
    borderRadius: radius.input,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.buttonHeight,
    paddingHorizontal: space[12],
  },
  focused: {
    borderColor: color.accent.primary,
    borderWidth: 2,
  },
  input: {
    color: color.text.primary,
    flex: 1,
    fontFamily: fontFamily.regular,
    fontSize: type.body.fontSize,
    lineHeight: type.body.lineHeight,
    paddingVertical: space[12],
  },
  clear: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
