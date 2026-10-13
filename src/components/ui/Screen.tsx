import type { ReactNode } from 'react';
import { ActivityIndicator, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Icon } from '@/src/components/ui/Icon';
import { useRefresh } from '@/src/hooks/useRefresh';
import { OfflineBanner } from '@/src/components/ui/OfflineBanner';
import { Text } from '@/src/components/ui/Text';
import { FLOATING_BAR_CLEARANCE } from '@/src/components/glass/FloatingTabBar';
import { gradientStyle } from '@/src/theme/gradientStyle';
import { color, gradient, layout, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';

import { DemoBanner } from './DemoBanner';

type ScreenProps = {
  title?: string;
  subtitle?: string;
  children?: ReactNode;
  headerRight?: ReactNode;
  showDemoBanner?: boolean;
  showOfflineBanner?: boolean;
  offlineCompact?: boolean;
  onRetry?: () => void;
  scroll?: boolean;
  maxWidth?: number;
  /** Re-reads this screen's data from our backend; adds pull-to-refresh and a web button. */
  onRefresh?: () => Promise<unknown> | unknown;
};

export function Screen({
  title,
  subtitle,
  children,
  headerRight,
  showDemoBanner = true,
  showOfflineBanner = false,
  offlineCompact = false,
  onRetry,
  scroll = true,
  maxWidth = layout.contentMax,
  onRefresh,
}: ScreenProps) {
  const { refreshing, refresh } = useRefresh(onRefresh ?? (() => undefined));
  // RefreshControl does nothing in a browser, so the web build gets a visible button.
  const refreshButton =
    onRefresh && Platform.OS === 'web' ? (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={refreshing ? 'Refreshing' : 'Refresh'}
        disabled={refreshing}
        onPress={refresh}
        style={styles.refreshButton}>
        {refreshing ? (
          <ActivityIndicator color={color.accent.primary} />
        ) : (
          <Icon name="refresh" size={layout.iconNav} color={color.accent.primary} />
        )}
      </Pressable>
    ) : null;
  const { offline, lastUpdated, usingDemo } = useCatalog();
  const { timeZone } = useSettings();

  const body = (
    <>
      {showOfflineBanner && offline ? (
        <OfflineBanner
          lastUpdated={lastUpdated}
          timeZone={timeZone}
          compact={offlineCompact}
          onRetry={onRetry}
        />
      ) : null}
      {showDemoBanner && usingDemo ? <DemoBanner /> : null}
      {children}
    </>
  );

  return (
    <View style={styles.backdrop}>
    <SafeAreaView edges={['top']} style={styles.safe}>
      <View style={[styles.gutter, { maxWidth }]}>
        {!title && refreshButton ? <View style={styles.refreshRow}>{refreshButton}</View> : null}
        {title ? (
          <View style={styles.header}>
            <View style={styles.titleRow}>
              <View style={styles.titleText}>
                <Text variant="h1">{title}</Text>
              </View>
              {headerRight}
              {refreshButton}
            </View>
            {subtitle ? (
              <Text variant="bodySmall" tone="secondary" style={styles.subtitle}>
                {subtitle}
              </Text>
            ) : null}
          </View>
        ) : null}
        {scroll ? (
          <ScrollView
            contentContainerStyle={styles.scrollContent}
            showsVerticalScrollIndicator={false}
            refreshControl={
              onRefresh ? (
                <RefreshControl
                  refreshing={refreshing}
                  onRefresh={refresh}
                  tintColor={color.accent.primary}
                  colors={[color.accent.primary]}
                  progressBackgroundColor={color.bg.surface}
                />
              ) : undefined
            }>
            {body}
          </ScrollView>
        ) : (
          <View style={styles.fill}>{body}</View>
        )}
      </View>
    </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    backgroundColor: color.bg.canvas,
    ...gradientStyle(gradient.screen),
    flex: 1,
  },
  safe: {
    backgroundColor: 'transparent',
    flex: 1,
  },
  gutter: {
    alignSelf: 'center',
    flex: 1,
    maxWidth: layout.contentMax,
    paddingHorizontal: layout.gutterMobile,
    width: '100%',
  },
  header: {
    marginBottom: space[16],
    marginTop: space[8],
  },
  titleRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[12],
  },
  titleText: {
    flex: 1,
    minWidth: 0,
  },
  refreshRow: { alignItems: 'flex-end' },
  refreshButton: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  subtitle: {
    marginTop: space[4],
  },
  fill: {
    flex: 1,
  },
  scrollContent: {
    paddingBottom: FLOATING_BAR_CLEARANCE + space[16],
  },
});
