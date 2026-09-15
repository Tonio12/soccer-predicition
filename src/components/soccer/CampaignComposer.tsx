import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { createCampaign } from '@/src/api/client';
import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { color, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

const TARGETS = [1.5, 1.8, 2, 2.5, 3];
const LENGTHS = [3, 5, 7, 10];

type CampaignComposerProps = {
  timeZone: string;
  replacing?: boolean;
  plain?: boolean;
  onCreated: (campaign: Campaign) => void;
};

export function CampaignComposer({ timeZone, replacing = false, plain = false, onCreated }: CampaignComposerProps) {
  const { showToast } = useToast();
  const [target, setTarget] = useState(2);
  const [days, setDays] = useState(7);
  const [busy, setBusy] = useState(false);

  return (
    <View style={plain ? styles.plain : styles.card}>
      {plain ? null : <Text variant="h3">New campaign</Text>}
      <Text variant="bodySmall" tone="secondary">
        Choose a combined-odds target and how many days to run. Each day is a mixed-market combination
        from that day’s bookmaker prices. Today and tomorrow stay open so the next slip can fill from
        live prices; later days open as their dates approach.
      </Text>
      <Text variant="label">Target combined odds</Text>
      <View style={styles.chips}>
        {TARGETS.map((value) => (
          <FilterChip
            key={value}
            label={value.toFixed(2)}
            selected={target === value}
            onPress={() => setTarget(value)}
            accessibilityLabel={`Target combined odds ${value.toFixed(2)}`}
          />
        ))}
      </View>
      <Text variant="label">Days to run</Text>
      <View style={styles.chips}>
        {LENGTHS.map((value) => (
          <FilterChip
            key={value}
            label={`${value} days`}
            selected={days === value}
            onPress={() => setDays(value)}
            accessibilityLabel={`Run for ${value} days`}
          />
        ))}
      </View>
      {replacing ? (
        <Text variant="bodySmall" tone="warning">
          Starting this campaign stops the one that is currently live. Its days stay in history.
        </Text>
      ) : null}
      <Button
        label={`Start ${days}-day campaign · ${target.toFixed(2)}`}
        loading={busy}
        onPress={() => {
          setBusy(true);
          createCampaign({ targetOdds: target, days, timeZone })
            .then((campaign) => {
              onCreated(campaign);
              setBusy(false);
            })
            .catch(() => {
              showToast("Couldn't start the campaign", { tone: 'error' });
              setBusy(false);
            });
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[12],
    padding: space[16],
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
  plain: {
    gap: space[12],
  },
});
