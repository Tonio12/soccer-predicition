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
};

export function SegmentedTabs({ tabs, value, onChange, accessibilityLabel }: SegmentedTabsProps) {
  return (
    <View accessibilityRole="tablist" accessibilityLabel={accessibilityLabel} style={styles.row}>
      {tabs.map((tab) => {
        const selected = tab.id === value;
        return (
          <Pressable
            key={tab.id}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => onChange(tab.id)}
            style={[styles.tab, selected && styles.selected]}>
            <Text variant="label" tone={selected ? 'accent' : 'secondary'}>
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
});
