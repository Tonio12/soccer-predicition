import { DefaultTheme } from 'expo-router';

import { color, fontFamily } from './tokens';

export const navigationTheme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    primary: color.accent.primary,
    background: color.bg.canvas,
    card: color.bg.surface,
    text: color.text.primary,
    border: color.border.subtle,
    notification: color.status.warning,
  },
  fonts: {
    ...DefaultTheme.fonts,
    regular: { fontFamily: fontFamily.regular, fontWeight: '400' as const },
    medium: { fontFamily: fontFamily.medium, fontWeight: '500' as const },
    bold: { fontFamily: fontFamily.bold, fontWeight: '700' as const },
    heavy: { fontFamily: fontFamily.bold, fontWeight: '700' as const },
  },
};
