import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Icon } from '@/src/components/ui/Icon';

import { Text } from '@/src/components/ui/Text';
import {
  addDaysKey,
  formatLongDate,
  isoFromDateKey,
  todayKey,
} from '@/src/lib/datetime';
import { color, layout, radius, space } from '@/src/theme/tokens';

type DateStripProps = {
  timeZone: string;
  selectedKey: string;
  onSelect: (key: string) => void;
  onOpenCalendar: () => void;
};

export function DateStrip({ timeZone, selectedKey, onSelect, onOpenCalendar }: DateStripProps) {
  const today = todayKey(timeZone);
  const keys = Array.from({ length: 8 }, (_, index) => addDaysKey(today, index - 1));

  return (
    <View style={styles.row}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.strip}>
        {keys.map((key) => {
          const selected = key === selectedKey;
          const label = key === today ? 'Today' : new Date(`${key}T12:00:00Z`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' });
          return (
            <Pressable
              key={key}
              accessibilityRole="button"
              accessibilityLabel={formatLongDate(isoFromDateKey(key), timeZone)}
              accessibilityState={{ selected }}
              onPress={() => onSelect(key)}
              style={[styles.chip, selected && styles.selected]}>
              <Text variant="label" tone={selected ? 'accent' : 'primary'}>
                {label}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Choose a date"
        onPress={onOpenCalendar}
        style={styles.calendar}>
        <Icon name="calendar" color={color.text.primary} size={layout.iconControl} />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  strip: {
    gap: space[8],
    paddingVertical: space[4],
  },
  chip: {
    borderColor: color.border.control,
    borderRadius: radius.pill,
    borderWidth: 1,
    minHeight: layout.touch,
    justifyContent: 'center',
    paddingHorizontal: space[16],
  },
  selected: {
    backgroundColor: color.accent.subtle,
    borderColor: color.accent.primary,
    borderWidth: 2,
  },
  calendar: {
    alignItems: 'center',
    borderColor: color.border.control,
    borderRadius: radius.pill,
    borderWidth: 1,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
