import { Pressable, StyleSheet } from 'react-native';

import { MotionIcon } from '@/src/components/ui/MotionIcon';
import { color, layout } from '@/src/theme/tokens';

type SaveButtonProps = {
  saved: boolean;
  homeName: string;
  awayName: string;
  onToggle: () => void;
};

export function SaveButton({ saved, homeName, awayName, onToggle }: SaveButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={
        saved ? `Remove ${homeName} vs ${awayName} from saved` : `Save ${homeName} vs ${awayName}`
      }
      accessibilityState={{ selected: saved }}
      onPress={onToggle}
      hitSlop={4}
      style={styles.hit}>
      <MotionIcon
        active={saved}
        name={saved ? 'bookmarkFilled' : 'bookmark'}
        color={saved ? color.accent.primary : color.text.secondary}
        size={layout.iconControl}
      />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  hit: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
