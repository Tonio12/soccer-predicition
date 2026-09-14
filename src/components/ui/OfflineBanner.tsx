import { StyleSheet, View } from 'react-native';

import { color, radius, space } from '@/src/theme/tokens';
import { formatTimestamp } from '@/src/lib/datetime';

import { Text } from './Text';

type OfflineBannerProps = {
  lastUpdated?: string | null;
  timeZone: string;
};

export function OfflineBanner({ lastUpdated, timeZone }: OfflineBannerProps) {
  return (
    <View accessibilityRole="alert" style={styles.banner}>
      <Text variant="label" tone="warning">
        You’re offline
      </Text>
      <Text variant="bodySmall" tone="secondary">
        {lastUpdated
          ? `Showing the last successful update from ${formatTimestamp(lastUpdated, timeZone)}.`
          : 'Connect to refresh match information.'}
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
