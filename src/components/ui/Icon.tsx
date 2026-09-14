import Ionicons from '@expo/vector-icons/Ionicons';
import type { ColorValue } from 'react-native';

import { layout } from '@/src/theme/tokens';

const names = {
  home: 'home-outline',
  campaign: 'bar-chart-outline',
  account: 'person-outline',
  picks: 'reader-outline',
  arrow: 'arrow-forward',
  chevron: 'chevron-forward',
  trophy: 'trophy-outline',
  calendar: 'calendar-outline',
  bookmark: 'bookmark-outline',
  bookmarkFilled: 'bookmark',
  settings: 'settings-outline',
  search: 'search-outline',
  close: 'close',
  check: 'checkmark',
  alert: 'alert-circle-outline',
  success: 'checkmark-circle-outline',
  minus: 'remove-circle-outline',
} as const;

type IconName = keyof typeof names;

type IconProps = {
  name: IconName;
  color: ColorValue;
  size?: number;
};

export function Icon({ name, color, size = layout.iconControl }: IconProps) {
  return <Ionicons name={names[name]} color={color} size={size} />;
}
