import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { OfflineBanner } from '@/src/components/ui/OfflineBanner';
import { Text } from '@/src/components/ui/Text';
import { color, editorial, layout, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';

import { DemoBanner } from './DemoBanner';

type ScreenProps = {
  title?: string;
  subtitle?: string;
  children?: ReactNode;
  headerRight?: ReactNode;
  showDemoBanner?: boolean;
  scroll?: boolean;
  maxWidth?: number;
};

export function Screen({
  title,
  subtitle,
  children,
  headerRight,
  showDemoBanner = true,
  scroll = true,
  maxWidth = layout.contentMax,
}: ScreenProps) {
  const { offline, lastUpdated, usingDemo } = useCatalog();
  const { timeZone } = useSettings();

  const body = (
    <>
      {offline ? <OfflineBanner lastUpdated={lastUpdated} timeZone={timeZone} /> : null}
      {showDemoBanner && usingDemo ? <DemoBanner /> : null}
      {children}
    </>
  );

  return (
    <SafeAreaView edges={['top']} style={styles.safe}>
      <View style={[styles.gutter, { maxWidth }]}>
        {title ? (
          <View style={styles.titleRow}>
            <View style={styles.titleBlock}>
              <Text variant="h1">{title}</Text>
              {subtitle ? (
                <Text variant="bodySmall" tone="secondary">
                  {subtitle}
                </Text>
              ) : null}
            </View>
            {headerRight}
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
  );
}

const styles = StyleSheet.create({
  safe: {
    backgroundColor: color.bg.canvas,
    flex: 1,
  },
  gutter: {
    alignSelf: 'center',
    flex: 1,
    maxWidth: layout.contentMax,
    paddingHorizontal: layout.gutterMobile,
    width: '100%',
  },
  titleRow: {
    alignItems: 'flex-start',
    flexDirection: 'row',
    gap: space[12],
    marginBottom: space[16],
    marginTop: space[8],
  },
  titleBlock: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  fill: {
    flex: 1,
  },
  scrollContent: {
    paddingBottom: editorial.navHeight + space[32],
  },
});
