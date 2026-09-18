import type { ReactNode } from 'react';
import { useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  View,
  type GestureResponderEvent,
} from 'react-native';

import { color, editorial, layout, motion, radius, space } from '@/src/theme/tokens';

import { Text } from './Text';

export type ButtonVariant = 'primary' | 'secondary' | 'tertiary' | 'destructive';

type ButtonProps = {
  label: string;
  onPress?: (event: GestureResponderEvent) => void;
  variant?: ButtonVariant;
  compact?: boolean;
  disabled?: boolean;
  loading?: boolean;
  icon?: ReactNode;
  accessibilityLabel?: string;
};

export function Button({
  label,
  onPress,
  variant = 'primary',
  compact = false,
  disabled = false,
  loading = false,
  icon,
  accessibilityLabel,
}: ButtonProps) {
  const [hovered, setHovered] = useState(false);
  const [pressed, setPressed] = useState(false);
  const [focused, setFocused] = useState(false);
  const inactive = disabled || loading;
  const height = compact ? layout.buttonHeightCompact : layout.buttonHeight;

  return (
    <View style={[styles.ring, focused && (variant === 'primary' ? styles.ringPrimary : styles.ringAccent)]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? label}
        accessibilityState={{ disabled: inactive, busy: loading }}
        disabled={inactive}
        onPress={inactive ? undefined : onPress}
        onHoverIn={() => setHovered(true)}
        onHoverOut={() => setHovered(false)}
        onPressIn={() => setPressed(true)}
        onPressOut={() => setPressed(false)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        style={[
          styles.base,
          { minHeight: Math.max(height, layout.touch), paddingVertical: layout.buttonHeight / 4 },
          variantStyle(variant, hovered, pressed),
          inactive && styles.disabled,
        ]}>
        {icon ? <View style={styles.icon}>{icon}</View> : null}
        <Text
          variant="label"
          style={{ color: labelColor(variant), flexShrink: 1, textAlign: 'center' }}>
          {label}
        </Text>
        {loading ? (
          <ActivityIndicator
            accessibilityLabel={`${label}, loading`}
            color={labelColor(variant)}
            style={styles.spinner}
          />
        ) : null}
      </Pressable>
    </View>
  );
}

function labelColor(variant: ButtonVariant): string {
  if (variant === 'primary') return color.accent.onPrimary;
  if (variant === 'destructive') return color.status.danger;
  return color.text.primary;
}

function variantStyle(variant: ButtonVariant, hovered: boolean, pressed: boolean) {
  if (variant === 'primary') {
    return {
      backgroundColor: pressed || hovered ? editorial.accentPressed : color.accent.primary,
      borderWidth: 2,
      borderColor: color.bg.canvas,
    };
  }
  if (variant === 'secondary') {
    return {
      backgroundColor: pressed || hovered ? color.bg.hover : color.bg.elevated,
      borderWidth: 1,
      borderColor: color.border.control,
    };
  }
  if (variant === 'destructive') {
    return {
      backgroundColor: pressed || hovered ? color.bg.hover : 'transparent',
      borderWidth: 1,
      borderColor: color.status.danger,
    };
  }
  return {
    backgroundColor: pressed || hovered ? color.bg.hover : 'transparent',
    borderWidth: 1,
    borderColor: 'transparent',
  };
}

const styles = StyleSheet.create({
  ring: {
    borderRadius: radius.button + 4,
    borderWidth: 2,
    borderColor: 'transparent',
  },
  ringAccent: {
    borderColor: color.accent.primary,
  },
  ringPrimary: {
    borderColor: color.bg.canvas,
  },
  base: {
    alignItems: 'center',
    borderRadius: radius.button,
    flexDirection: 'row',
    gap: space[8],
    justifyContent: 'center',
    paddingHorizontal: space[16],
    transitionDuration: `${motion.hover}ms`,
  },
  icon: {
    alignItems: 'center',
    height: layout.iconControl,
    justifyContent: 'center',
    width: layout.iconControl,
  },
  spinner: {
    marginLeft: space[4],
  },
  disabled: {
    opacity: 0.5,
  },
});
