import { useRouter } from 'expo-router';
import { View } from 'react-native';
import { DailyCombination } from '@/src/components/soccer/DailyCombination';
import { Button } from '@/src/components/ui/Button';
import { Screen } from '@/src/components/ui/Screen';
import { editorial, space } from '@/src/theme/tokens';

export default function CombinationScreen() {
  const router = useRouter();
  return <Screen title="Combination analysis" subtitle="Each selection, explained" maxWidth={editorial.columnMax}>
    <View style={{ gap: space[16] }}>
      <Button label="Back to Home" variant="tertiary" onPress={() => router.replace('/(tabs)')} />
      <DailyCombination expanded />
    </View>
  </Screen>;
}
