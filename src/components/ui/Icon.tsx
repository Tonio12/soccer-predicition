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
  crown: 'ribbon-outline',
  globe: 'globe-outline',
  clock: 'time-outline',
  pitch: 'football-outline',
  calendar: 'calendar-outline',
  bookmark: 'bookmark-outline',
  bookmarkFilled: 'bookmark',
  settings: 'settings-outline',
  search: 'search-outline',
  close: 'close',
  check: 'checkmark',
  add: 'add',
  more: 'ellipsis-horizontal',
  lock: 'lock-closed-outline',
  filter: 'options-outline',
  refresh: 'refresh-outline',
  chevronBack: 'chevron-back',
  chevronDown: 'chevron-down',
  alert: 'alert-circle-outline',
  success: 'checkmark-circle-outline',
  successFilled: 'checkmark-circle',
  minus: 'remove-circle-outline',
  info: 'information-circle-outline',
  trash: 'trash-outline',
  copy: 'copy-outline',
} as const;

type IconName = keyof typeof names;

type IconProps = {
  name: IconName;
  color: ColorValue;
  size?: number;
};

export function Icon({ name, color, size = layout.iconControl }: IconProps) {
  return (
    <Ionicons
      allowFontScaling={false}
      color={color}
      name={names[name]}
      size={size}
      style={{ height: size, overflow: 'visible', width: size }}
    />
  );
}
