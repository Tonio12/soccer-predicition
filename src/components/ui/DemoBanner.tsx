import { StyleSheet, View } from 'react-native';

import { color, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';

import { Text } from './Text';

export function DemoBanner() {
  const { source } = useCatalog();
  const body =
    source === 'demo-fallback'
      ? 'The prediction API is unreachable, so this screen is using labeled client samples.'
      : 'This catalog is a local bootstrap sample for the Poisson model, not a live stats feed.';

  return (
    <View accessibilityRole="alert" style={styles.banner}>
      <Text variant="label" tone="warning">
        Demo data
      </Text>
      <Text variant="bodySmall" tone="secondary">
        {body}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: color.bg.elevated,
    borderColor: color.status.warning,
    borderRadius: radius.button,
    borderWidth: 1,
    gap: space[4],
    marginBottom: space[16],
    paddingHorizontal: space[16],
    paddingVertical: space[12],
  },
});
