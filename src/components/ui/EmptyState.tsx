import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { space } from '@/src/theme/tokens';

import { Text } from './Text';

type EmptyStateProps = {
  title: string;
  body: string;
  action?: ReactNode;
};

export function EmptyState({ title, body, action }: EmptyStateProps) {
  return (
    <View style={styles.wrap}>
      <Text variant="h3">{title}</Text>
      <Text variant="body" tone="secondary">
        {body}
      </Text>
      {action}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    gap: space[8],
    paddingVertical: space[24],
  },
});
