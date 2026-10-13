import { Tabs } from 'expo-router';

import { FloatingTabBar } from '@/src/components/glass/FloatingTabBar';
import { MatchesFilterProvider } from '@/src/store/filters';
import { color } from '@/src/theme/tokens';

/**
 * Primary navigation is Home, Picks, Campaigns, Account. Saved lives under Account;
 * the weekend board is reached from Picks and Home, so both stay routable but hidden
 * from the bar.
 */
export default function TabLayout() {
  return (
    <MatchesFilterProvider>
      <Tabs
        tabBar={(props) => <FloatingTabBar {...props} />}
        screenOptions={{
          headerShown: false,
          tabBarHideOnKeyboard: true,
          sceneStyle: { backgroundColor: color.bg.canvas },
        }}>
        <Tabs.Screen name="index" options={{ title: 'Home' }} />
        <Tabs.Screen name="matches" options={{ title: 'Picks' }} />
        <Tabs.Screen name="campaigns" options={{ title: 'Campaigns' }} />
        <Tabs.Screen name="settings" options={{ title: 'Account' }} />
        <Tabs.Screen name="saved" options={{ title: 'Saved', href: null }} />
        <Tabs.Screen name="weekend" options={{ title: 'Weekend', href: null }} />
      </Tabs>
    </MatchesFilterProvider>
  );
}
