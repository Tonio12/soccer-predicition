import { Pressable, StyleSheet, View } from 'react-native';

import { color, layout, radius, space } from '@/src/theme/tokens';
import { formatTimestamp } from '@/src/lib/datetime';

import { Icon } from './Icon';
import { Text } from './Text';

type OfflineBannerProps = {
  lastUpdated?: string | null;
  timeZone: string;
  compact?: boolean;
  onRetry?: () => void;
};

export function OfflineBanner({ lastUpdated, timeZone, compact = false, onRetry }: OfflineBannerProps) {
  const updated = lastUpdated ? formatTimestamp(lastUpdated, timeZone) : null;

  if (compact) {
    return (
      <View accessibilityRole="alert" style={styles.compact}>
        <View style={styles.dot} />
        <Text variant="caption" tone="secondary" style={styles.flex}>
          Offline{updated ? ` · Updated ${updated}` : ''}
        </Text>
        {onRetry ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Retry"
            onPress={onRetry}
            style={styles.retry}>
            <Icon name="refresh" color={color.accent.primary} size={layout.iconControl} />
            <Text variant="label" tone="accent">
              Retry
            </Text>
          </Pressable>
        ) : null}
      </View>
    );
  }

  return (
    <View accessibilityRole="alert" style={styles.banner}>
      <Text variant="label" tone="warning">
        You’re offline
      </Text>
      <Text variant="bodySmall" tone="secondary">
        {updated
          ? `Showing the last successful update from ${updated}.`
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
  compact: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    marginBottom: space[12],
  },
  dot: {
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    height: space[8],
    width: space[8],
  },
  flex: {
    flex: 1,
  },
  retry: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
    minHeight: layout.touch,
    paddingHorizontal: space[4],
  },
});
