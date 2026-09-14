import { Text as RNText, type TextProps as RNTextProps, type TextStyle } from 'react-native';

import { color, fontFamilyForWeight, type, type TypeVariant } from '@/src/theme/tokens';

const TABULAR_VARIANTS: TypeVariant[] = ['score', 'display', 'caption', 'label', 'bodySmall'];

export type AppTextProps = RNTextProps & {
  variant?: TypeVariant;
  tone?: 'primary' | 'secondary' | 'muted' | 'accent' | 'danger' | 'warning' | 'info';
};

const toneColor = {
  primary: color.text.primary,
  secondary: color.text.secondary,
  muted: color.text.muted,
  accent: color.accent.primary,
  danger: color.status.danger,
  warning: color.status.warning,
  info: color.status.info,
} as const;

export function Text({
  variant = 'body',
  tone = 'primary',
  style,
  ...rest
}: AppTextProps) {
  const token = type[variant];

  const variantStyle: TextStyle = {
    color: toneColor[tone],
    fontSize: token.fontSize,
    lineHeight: token.lineHeight,
    fontWeight: token.fontWeight,
    fontFamily: fontFamilyForWeight(token.fontWeight),
    ...(TABULAR_VARIANTS.includes(variant) ? { fontVariant: ['tabular-nums'] } : null),
  };

  return <RNText style={[variantStyle, style]} {...rest} />;
}
