import { StyleSheet, View } from 'react-native';

import { space } from '@/src/theme/tokens';

import { Button } from './Button';
import { Text } from './Text';

type ErrorStateProps = {
  title?: string;
  body: string;
  onRetry: () => void;
};

export function ErrorState({
  title = 'Could not load this content',
  body,
  onRetry,
}: ErrorStateProps) {
  return (
    <View style={styles.wrap}>
      <Text variant="h3">{title}</Text>
      <Text variant="body" tone="secondary">
        {body}
      </Text>
      <Button label="Try again" onPress={onRetry} />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[12],
    paddingVertical: space[16],
  },
});
