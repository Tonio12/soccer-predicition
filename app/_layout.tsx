import {
  Inter_400Regular,
  Inter_500Medium,
  Inter_600SemiBold,
  Inter_700Bold,
  useFonts,
} from '@expo-google-fonts/inter';
import { BarlowCondensed_700Bold } from '@expo-google-fonts/barlow-condensed';
import { Stack, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import 'react-native-reanimated';

import { ToastProvider } from '@/src/components/ui/Toast';
import { CatalogProvider } from '@/src/store/catalog';
import { SavedProvider } from '@/src/store/saved';
import { SettingsProvider } from '@/src/store/settings';
import { useReducedMotion } from '@/src/lib/reducedMotion';
import { color } from '@/src/theme/tokens';
import { navigationTheme } from '@/src/theme/navigation';

export { ErrorBoundary } from 'expo-router';

export const unstable_settings = {
  initialRouteName: '(tabs)',
};

SplashScreen.preventAutoHideAsync().catch(() => undefined);

export default function RootLayout() {
  const reducedMotion = useReducedMotion();
  const [loaded, fontError] = useFonts({
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
    BarlowCondensed_700Bold,
  });
  const ready = loaded || Boolean(fontError);

  useEffect(() => {
    if (ready) {
      SplashScreen.hideAsync().catch(() => undefined);
    }
  }, [ready]);

  if (!ready) {
    return null;
  }

  return (
    <SafeAreaProvider>
      <ThemeProvider value={navigationTheme}>
        <ToastProvider>
          <SettingsProvider>
            <SavedProvider>
              <CatalogProvider>
                <StatusBar style="dark" />
                <Stack
                  screenOptions={{
                    headerShown: false,
                    animation: reducedMotion ? 'none' : 'slide_from_right',
                    contentStyle: { backgroundColor: color.bg.canvas },
                  }}>
                  <Stack.Screen name="(tabs)" />
                  <Stack.Screen name="match/[id]" />
                  <Stack.Screen name="campaign/[id]" />
                  <Stack.Screen name="combination" />
                  <Stack.Screen name="gallery" />
                </Stack>
              </CatalogProvider>
            </SavedProvider>
          </SettingsProvider>
        </ToastProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
