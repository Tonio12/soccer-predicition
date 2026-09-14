import { Tabs } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon } from '@/src/components/ui/Icon';
import { MatchesFilterProvider } from '@/src/store/filters';
import { color, editorial, fontFamily, layout, space, type, zIndex } from '@/src/theme/tokens';

export default function TabLayout() {
  const insets = useSafeAreaInsets();
  return (
    <MatchesFilterProvider>
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarActiveTintColor: color.accent.primary,
          tabBarInactiveTintColor: color.text.muted,
          tabBarLabelStyle: {
            fontFamily: fontFamily.semibold,
            fontSize: type.label.fontSize,
            lineHeight: type.label.lineHeight,
          },
          tabBarStyle: {
            height: editorial.navHeight + insets.bottom,
            paddingTop: space[8],
            paddingBottom: Math.max(insets.bottom, space[8]),
            backgroundColor: color.bg.surface,
            borderTopColor: color.border.subtle,
            borderTopWidth: 1,
            zIndex: zIndex.navigation,
          },
          sceneStyle: {
            backgroundColor: color.bg.canvas,
          },
        }}>
        <Tabs.Screen
          name="index"
          options={{
            title: 'Home',
            tabBarIcon: ({ color: iconColor }) => (
              <Icon name="home" color={iconColor} size={layout.iconNav} />
            ),
          }}
        />
        <Tabs.Screen
          name="matches"
          options={{
            title: 'Picks',
            tabBarIcon: ({ color: iconColor }) => (
              <Icon name="picks" color={iconColor} size={layout.iconNav} />
            ),
          }}
        />
        <Tabs.Screen
          name="saved"
          options={{
            title: 'Saved',
            href: null,
            tabBarIcon: ({ color: iconColor }) => (
              <Icon name="bookmark" color={iconColor} size={layout.iconNav} />
            ),
          }}
        />
        <Tabs.Screen name="campaigns" options={{ title: 'Campaigns', tabBarIcon: ({ color: iconColor }) => <Icon name="campaign" color={iconColor} size={layout.iconNav} /> }} />
        <Tabs.Screen
          name="settings"
          options={{
            title: 'Account',
            tabBarIcon: ({ color: iconColor }) => (
              <Icon name="account" color={iconColor} size={layout.iconNav} />
            ),
          }}
        />
      </Tabs>
    </MatchesFilterProvider>
  );
}
