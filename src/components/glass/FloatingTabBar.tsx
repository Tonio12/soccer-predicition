import type { BottomTabBarProps } from 'expo-router/build/react-navigation/bottom-tabs';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { MotionIcon } from '@/src/components/ui/MotionIcon';
import { Text } from '@/src/components/ui/Text';
import { color, fontFamily, glass, layout, radius, space, zIndex } from '@/src/theme/tokens';

const ICONS = {
  index: 'home',
  matches: 'picks',
  campaigns: 'campaign',
  settings: 'account',
} as const;

const ORDER = ['index', 'matches', 'campaigns', 'settings'] as const;

/** Space screens must leave at the bottom so content clears the floating bar. */
export const FLOATING_BAR_CLEARANCE = layout.touch + space[48] + space[16];

/** Floating pill: the active tab expands into a mint pill with icon and label. */
export function FloatingTabBar({ state, descriptors, navigation }: BottomTabBarProps) {
  const insets = useSafeAreaInsets();
  const routes = ORDER.map((name) => state.routes.find((route) => route.name === name)).filter(
    (route): route is (typeof state.routes)[number] => Boolean(route),
  );
  const activeName = state.routes[state.index]?.name;
  return (
    <View
      pointerEvents="box-none"
      style={[styles.wrap, { paddingBottom: Math.max(insets.bottom, space[12]) }]}>
      <View style={styles.bar} accessibilityRole="tablist">
        {routes.map((route) => {
          const focused = route.name === activeName;
          const label = descriptors[route.key]?.options.title ?? route.name;
          const tint = focused ? color.accent.onPrimary : color.text.secondary;
          return (
            <Pressable
              key={route.key}
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              accessibilityLabel={label}
              onPress={() => {
                const event = navigation.emit({
                  type: 'tabPress',
                  target: route.key,
                  canPreventDefault: true,
                });
                if (!focused && !event.defaultPrevented) navigation.navigate(route.name);
              }}
              style={[styles.tab, focused ? styles.tabActive : styles.tabIdle]}>
              <MotionIcon
                active={focused}
                name={ICONS[route.name as keyof typeof ICONS]}
                color={tint}
                size={layout.iconNav}
              />
              {focused ? (
                <Text numberOfLines={1} style={[styles.label, { color: tint }]}>
                  {label}
                </Text>
              ) : null}
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    alignItems: 'center',
    bottom: 0,
    left: 0,
    paddingHorizontal: space[16],
    position: 'absolute',
    right: 0,
    zIndex: zIndex.navigation,
  },
  bar: {
    alignItems: 'center',
    backgroundColor: color.bg.surface,
    borderColor: glass.border,
    borderRadius: radius.pill,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[8],
    maxWidth: 420,
    padding: space[8],
  },
  tab: {
    alignItems: 'center',
    borderRadius: radius.pill,
    flexDirection: 'row',
    gap: space[8],
    height: layout.touch + 4,
    justifyContent: 'center',
  },
  tabIdle: { backgroundColor: glass.fill, width: layout.touch + 4 },
  tabActive: { backgroundColor: color.accent.primary, paddingHorizontal: space[20] },
  label: { fontFamily: fontFamily.semibold, fontSize: 14, lineHeight: 20 },
});
