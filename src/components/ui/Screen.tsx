import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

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
}: ScreenProps) {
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
        {title ? (
          <View style={styles.header}>
            <View style={styles.titleRow}>
              <View style={styles.titleText}>
                <Text variant="h1">{title}</Text>
              </View>
              {headerRight}
            </View>
            {subtitle ? (
              <Text variant="bodySmall" tone="secondary" style={styles.subtitle}>
                {subtitle}
              </Text>
            ) : null}
          </View>
        ) : null}
        {scroll ? (
          <ScrollView contentContainerStyle={styles.scrollContent} showsVerticalScrollIndicator={false}>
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
