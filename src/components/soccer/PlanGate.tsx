import { StyleSheet, View } from 'react-native';

import { Button } from '@/src/components/ui/Button';
import { Text } from '@/src/components/ui/Text';
import { color, radius, space } from '@/src/theme/tokens';
import { useSettings } from '@/src/store/settings';

type PlanGateProps = {
  title: string;
  body: string;
};

export function PlanGate({ title, body }: PlanGateProps) {
  const { setPlan } = useSettings();

  return (
    <View style={styles.card}>
      <Text variant="h3">{title}</Text>
      <Text variant="body" tone="secondary">
        {body}
      </Text>
      <Text variant="bodySmall" tone="secondary">
        Billing is not connected. Pro on this device is a preview switch in Settings.
      </Text>
      <Button label="Use Pro preview" onPress={() => setPlan('pro')} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.elevated,
    borderColor: color.border.control,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[12],
    padding: space[16],
  },
});
