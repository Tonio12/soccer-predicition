import { StyleSheet, View } from 'react-native';

import { Text } from '@/src/components/ui/Text';
import { formatTimestamp } from '@/src/lib/datetime';
import { color, radius, space } from '@/src/theme/tokens';
import type { FormItem } from '@/src/types/football';

const RESULT_TONE = {
  W: 'accent',
  D: 'secondary',
  L: 'danger',
} as const;

type TeamFormProps = {
  teamName: string;
  items: FormItem[];
  timeZone: string;
};

export function TeamForm({ teamName, items, timeZone }: TeamFormProps) {
  const ordered = items.slice(-5);

  return (
    <View style={styles.wrap}>
      <View style={styles.heading}>
        <Text variant="h3">{teamName} form</Text>
        <Text variant="caption" tone="muted">
          Latest →
        </Text>
      </View>
      {ordered.length === 0 ? (
        <Text variant="body" tone="secondary">
          Recent completed matches are unavailable.
        </Text>
      ) : (
        <View style={styles.row}>
          {ordered.map((item) => (
            <View
              key={item.id}
              accessibilityLabel={`${item.result} against ${item.opponent} on ${formatTimestamp(item.dateUtc, timeZone)}${
                item.score ? `, ${item.score.for}–${item.score.against}` : ''
              }`}
              style={styles.chip}>
              <Text variant="label" tone={RESULT_TONE[item.result]}>
                {item.result}
              </Text>
            </View>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
  },
  heading: {
    alignItems: 'baseline',
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
  chip: {
    alignItems: 'center',
    backgroundColor: color.bg.elevated,
    borderColor: color.border.subtle,
    borderRadius: radius.pill,
    borderWidth: 1,
    minHeight: 44,
    minWidth: 44,
    justifyContent: 'center',
    paddingHorizontal: space[12],
  },
});
