import { Pressable, StyleSheet, View } from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import {
  addDaysKey,
  formatLongDate,
  formatPicksDate,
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
  const minKey = addDaysKey(today, -14);
  const maxKey = addDaysKey(today, 14);
  const prev = addDaysKey(selectedKey, -1);
  const next = addDaysKey(selectedKey, 1);
  const canPrev = prev >= minKey;
  const canNext = next <= maxKey;

  return (
    <View style={styles.row}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Previous day"
        disabled={!canPrev}
        onPress={() => canPrev && onSelect(prev)}
        style={[styles.arrow, !canPrev && styles.disabled]}>
        <Icon name="chevronBack" color={color.text.primary} size={layout.iconControl} />
      </Pressable>
      <Text variant="label" style={styles.date}>
        {formatPicksDate(isoFromDateKey(selectedKey), timeZone)}
      </Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Next day"
        disabled={!canNext}
        onPress={() => canNext && onSelect(next)}
        style={[styles.arrow, !canNext && styles.disabled]}>
        <Icon name="chevron" color={color.text.primary} size={layout.iconControl} />
      </Pressable>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`Choose a date, currently ${formatLongDate(isoFromDateKey(selectedKey), timeZone)}`}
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
    gap: space[4],
  },
  arrow: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  disabled: {
    opacity: 0.35,
  },
  date: {
    flex: 1,
    textAlign: 'center',
  },
  calendar: {
    alignItems: 'center',
    borderColor: color.border.subtle,
    borderRadius: radius.pill,
    borderWidth: 1,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
