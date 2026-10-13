import { useState } from 'react';

import { Icon } from './Icon';
import { StyleSheet, TextInput, View, type KeyboardTypeOptions } from 'react-native';

import { color, fontFamily, layout, radius, space, type } from '@/src/theme/tokens';

import { Text } from './Text';

type InputProps = {
  label: string;
  value: string;
  onChangeText: (value: string) => void;
  placeholder?: string;
  error?: string;
  accessibilityHint?: string;
  keyboardType?: KeyboardTypeOptions;
};

export function Input({
  label,
  value,
  onChangeText,
  placeholder,
  error,
  accessibilityHint,
  keyboardType,
}: InputProps) {
  const [focused, setFocused] = useState(false);

  return (
    <View style={styles.wrap}>
      <Text variant="label" nativeID={`${label}-label`}>
        {label}
      </Text>
      <TextInput
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        placeholderTextColor={color.text.muted}
        accessibilityLabel={label}
        accessibilityHint={accessibilityHint}
        keyboardType={keyboardType}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        style={[
          styles.field,
          focused && styles.focused,
          error ? styles.errorBorder : null,
        ]}
      />
      {error ? (
        <View style={styles.errorRow} accessibilityLiveRegion="polite">
          <Icon name="alert" color={color.status.danger} size={layout.iconControl} />
          <Text variant="bodySmall" tone="danger">
            {error}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
  },
  field: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.control,
    borderRadius: radius.input,
    borderWidth: 1,
    color: color.text.primary,
    fontFamily: fontFamily.regular,
    fontSize: type.body.fontSize,
    lineHeight: type.body.lineHeight,
    minHeight: layout.buttonHeight,
    paddingHorizontal: space[16],
    paddingVertical: space[12],
  },
  focused: {
    borderWidth: 2,
    borderColor: color.accent.primary,
  },
  errorBorder: {
    borderColor: color.status.danger,
  },
  errorRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
});
