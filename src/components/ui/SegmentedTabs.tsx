import { Pressable, StyleSheet, View } from 'react-native';

import { color, radius, space } from '@/src/theme/tokens';

import { Text } from './Text';

type TabItem = {
  id: string;
  label: string;
};

type SegmentedTabsProps = {
  tabs: TabItem[];
  value: string;
  onChange: (id: string) => void;
  accessibilityLabel?: string;
  appearance?: 'segmented' | 'underline' | 'filled';
};

export function SegmentedTabs({
  tabs,
  value,
  onChange,
  accessibilityLabel,
  appearance = 'segmented',
}: SegmentedTabsProps) {
  const underline = appearance === 'underline';
  const filled = appearance === 'filled';
  return (
    <View
      accessibilityRole="tablist"
      accessibilityLabel={accessibilityLabel}
      style={underline ? styles.underlineRow : filled ? styles.filledRow : styles.row}>
      {tabs.map((tab) => {
        const selected = tab.id === value;
        return (
          <Pressable
            key={tab.id}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => onChange(tab.id)}
            style={[
              underline ? styles.underlineTab : filled ? styles.filledTab : styles.tab,
              selected &&
                (underline
                  ? styles.underlineSelected
                  : filled
                    ? styles.filledSelected
                    : styles.selected),
            ]}>
            <Text
              variant="label"
              tone={filled && selected ? undefined : selected ? 'accent' : 'secondary'}
              style={filled && selected ? styles.filledLabel : undefined}>
              {tab.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.button,
    borderWidth: 1,
    flexDirection: 'row',
    padding: space[4],
  },
  tab: {
    alignItems: 'center',
    borderRadius: radius.input,
    flex: 1,
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: space[12],
    paddingVertical: space[8],
  },
  selected: {
    backgroundColor: color.accent.subtle,
  },
  underlineRow: {
    borderBottomColor: color.border.subtle,
    borderBottomWidth: 1,
    flexDirection: 'row',
    gap: space[24],
  },
  underlineTab: {
    justifyContent: 'center',
    minHeight: 44,
    paddingBottom: space[8],
    borderBottomWidth: 2,
    borderBottomColor: 'transparent',
  },
  underlineSelected: {
    borderBottomColor: color.accent.primary,
  },
  filledRow: {
    backgroundColor: color.bg.elevated,
    borderRadius: radius.button,
    flexDirection: 'row',
    gap: space[4],
    padding: space[4],
  },
  filledTab: {
    alignItems: 'center',
    borderRadius: radius.input,
    flex: 1,
    justifyContent: 'center',
    minHeight: 44,
    paddingHorizontal: space[8],
    paddingVertical: space[8],
  },
  filledSelected: {
    backgroundColor: color.accent.primary,
  },
  filledLabel: {
    color: color.accent.onPrimary,
  },
});
