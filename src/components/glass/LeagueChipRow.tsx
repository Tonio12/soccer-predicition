import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { Crest } from '@/src/components/ui/Crest';
import { Text } from '@/src/components/ui/Text';
import { color, glass, layout, space } from '@/src/theme/tokens';

export type LeagueChip = { id: string; name: string };

type LeagueChipRowProps = {
  items: LeagueChip[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
};

/** Horizontal row of circular league badges; the first entry clears the filter. */
export function LeagueChipRow({ items, selectedId, onSelect }: LeagueChipRowProps) {
  const all: LeagueChip[] = [{ id: '', name: 'All' }, ...items];
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
      {all.map((item) => {
        const active = (item.id || null) === selectedId;
        return (
          <Pressable
            key={item.id || 'all'}
            accessibilityRole="button"
            accessibilityState={{ selected: active }}
            accessibilityLabel={item.id ? `Show ${item.name}` : 'Show all leagues'}
            onPress={() => onSelect(item.id || null)}
            style={styles.item}>
            <View style={[styles.ring, active && styles.ringActive]}>
              <Crest name={item.name} size={layout.touch + 8} />
            </View>
            <Text variant="caption" tone={active ? 'accent' : 'secondary'} numberOfLines={1} style={styles.label}>
              {item.name}
            </Text>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { gap: space[16], paddingVertical: space[4] },
  item: { alignItems: 'center', gap: space[8], minWidth: layout.touch + 16 },
  ring: {
    alignItems: 'center',
    borderColor: glass.border,
    borderRadius: 40,
    borderWidth: 2,
    justifyContent: 'center',
    padding: 2,
  },
  ringActive: { borderColor: color.accent.primary },
  label: { maxWidth: 72, textAlign: 'center' },
});
