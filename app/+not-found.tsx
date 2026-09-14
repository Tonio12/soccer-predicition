import { Link, Stack } from 'expo-router';
import { StyleSheet } from 'react-native';

import { Screen } from '@/src/components/ui/Screen';
import { Text } from '@/src/components/ui/Text';
import { color, space } from '@/src/theme/tokens';

export default function NotFoundScreen() {
  return (
    <>
      <Stack.Screen options={{ headerShown: false }} />
      <Screen title="Screen not found" showDemoBanner={false}>
        <Text variant="body" tone="secondary">
          This screen does not exist.
        </Text>
        <Link href="/" style={styles.link}>
          <Text variant="label" tone="accent">
            Go to Home
          </Text>
        </Link>
      </Screen>
    </>
  );
}

const styles = StyleSheet.create({
  link: {
    marginTop: space[16],
    minHeight: 44,
    justifyContent: 'center',
    borderBottomColor: color.accent.primary,
    borderBottomWidth: 1,
    alignSelf: 'flex-start',
  },
});
