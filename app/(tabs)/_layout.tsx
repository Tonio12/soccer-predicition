import { Tabs } from 'expo-router';
import { StyleSheet, View, type ColorValue } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { MotionIcon } from '@/src/components/ui/MotionIcon';
import { Text } from '@/src/components/ui/Text';
import { MatchesFilterProvider } from '@/src/store/filters';
import { color, editorial, fontFamily, layout, radius, space, type, zIndex } from '@/src/theme/tokens';

function TabIcon({
  name,
  color: iconColor,
  focused,
}: {
  name: 'home' | 'picks' | 'calendar' | 'campaign' | 'account' | 'bookmark';
  color: ColorValue;
  focused: boolean;
}) {
  return (
    <View style={[styles.iconWrap, focused && styles.iconFocused]}>
      <MotionIcon active={focused} name={name} color={iconColor} size={layout.iconNav} />
    </View>
  );
}

export default function TabLayout() {
  const insets = useSafeAreaInsets();
  return (
    <MatchesFilterProvider>
      <Tabs
        safeAreaInsets={{ bottom: 0 }}
        screenOptions={{
          headerShown: false,
          tabBarHideOnKeyboard: true,
          tabBarActiveTintColor: color.accent.primary,
          tabBarInactiveTintColor: color.text.muted,
          tabBarLabel: ({ color: labelColor, children }) => (
            <Text
              numberOfLines={1}
              adjustsFontSizeToFit
              minimumFontScale={0.75}
              style={{
                color: labelColor,
                fontFamily: fontFamily.semibold,
                fontSize: type.caption.fontSize,
                lineHeight: type.caption.lineHeight,
                textAlign: 'center',
              }}>
              {children}
            </Text>
          ),
          tabBarIconStyle: styles.iconSlot,
          tabBarItemStyle: styles.item,
          tabBarStyle: [
            styles.bar,
            {
              height: editorial.navHeight + insets.bottom,
              paddingBottom: Math.max(insets.bottom, space[8]),
            },
          ],
          sceneStyle: {
            backgroundColor: color.bg.canvas,
          },
        }}>
        <Tabs.Screen
          name="index"
          options={{
            title: 'Home',
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="home" color={iconColor} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="matches"
          options={{
            title: 'Picks',
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="picks" color={iconColor} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="saved"
          options={{
            title: 'Saved',
            href: null,
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="bookmark" color={iconColor} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="weekend"
          options={{
            title: 'Weekend',
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="calendar" color={iconColor} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="campaigns"
          options={{
            title: 'Campaigns',
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="campaign" color={iconColor} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="settings"
          options={{
            title: 'Account',
            tabBarIcon: ({ color: iconColor, focused }) => (
              <TabIcon name="account" color={iconColor} focused={focused} />
            ),
          }}
        />
      </Tabs>
    </MatchesFilterProvider>
  );
}

const styles = StyleSheet.create({
  bar: {
    backgroundColor: color.bg.surface,
    borderTopColor: color.border.subtle,
    borderTopWidth: 1,
    overflow: 'visible',
    paddingTop: space[4],
    zIndex: zIndex.navigation,
  },
  item: {
    overflow: 'visible',
    paddingTop: space[4],
  },
  iconSlot: {
    height: layout.iconNav + space[8],
    overflow: 'visible',
    width: layout.iconNav + space[24],
  },
  iconWrap: {
    alignItems: 'center',
    borderRadius: radius.input,
    height: layout.iconNav + space[8],
    justifyContent: 'center',
    minWidth: layout.iconNav + space[16],
    overflow: 'visible',
    paddingHorizontal: space[8],
  },
  iconFocused: {
    backgroundColor: color.accent.subtle,
  },
});
