import { Platform, type ViewStyle } from 'react-native';

/** CSS linear-gradient as a View style: native uses the RN prop, web uses CSS. */
export function gradientStyle(value: string): ViewStyle {
  return (
    Platform.OS === 'web'
      ? { backgroundImage: value }
      : { experimental_backgroundImage: value }
  ) as ViewStyle;
}
