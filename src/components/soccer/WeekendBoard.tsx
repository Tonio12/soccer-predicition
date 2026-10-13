import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';

import { Crest } from '@/src/components/ui/Crest';
import { Icon } from '@/src/components/ui/Icon';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Text } from '@/src/components/ui/Text';
import { parseFixture } from '@/src/lib/campaign';
import { formatKickoff } from '@/src/lib/datetime';
import { displayTeamName } from '@/src/lib/teamNames';
import { color, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { StakeDoubleLeg, WeekendSlip } from '@/src/types/football';

function jointCopy(probability: number): string {
  if (!Number.isFinite(probability) || probability <= 0) return 'unavailable';
  if (probability < 0.01) return 'under 1%';
  return `${Math.min(99, Math.max(1, Math.round(probability * 100)))}%`;
}

function SlipRow({ leg }: { leg: StakeDoubleLeg }) {
  const router = useRouter();
  const { getBundle } = useCatalog();
  const { timeZone } = useSettings();
  const bundle = getBundle(leg.matchId);
  const parsed = parseFixture(leg.label);
  const home = bundle?.match.home.name ?? parsed.home;
  const away = bundle?.match.away.name ?? parsed.away;
  const pick = leg.selection || parsed.pick;
  const percent =
    leg.modelP != null && Number.isFinite(leg.modelP)
      ? `${Math.min(99, Math.max(1, Math.round(leg.modelP * 100)))}% model probability`
      : 'Probability unavailable';
  const kickoff = bundle?.match.kickoffUtc ?? leg.kickoffUtc;
  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={`Analyze ${home} versus ${away}, ${pick}, odds ${leg.odds.toFixed(2)}`}
      onPress={() => router.push(`/match/${leg.matchId}`)}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
      <View style={styles.crests}>
        <Crest name={home} uri={bundle?.match.home.crestUrl} size={layout.crestCard} />
        <Crest name={away} uri={bundle?.match.away.crestUrl} size={layout.crestCard} />
      </View>
      <View style={styles.copy}>
        <Text variant="label">
          {displayTeamName(home)}
          {'\n'}
          {displayTeamName(away)}
        </Text>
        <Text variant="bodySmall">{pick}</Text>
        <Text variant="caption" tone="secondary">
          {percent}
          {kickoff ? ` · ${formatKickoff(kickoff, timeZone)}` : ''}
        </Text>
      </View>
      <Text variant="h3" tone="accent" style={styles.price}>
        {leg.odds.toFixed(2)}
      </Text>
      <Icon name="chevron" color={color.text.muted} />
    </Pressable>
  );
}

function SlipList({ slip }: { slip: WeekendSlip }) {
  const { usingDemo } = useCatalog();
  return (
    <View style={styles.slip}>
      <View style={styles.heading}>
        <View style={styles.copy}>
          <Text variant="h3">{slip.title}</Text>
          <Text variant="bodySmall" tone="secondary">
            {slip.legs.length} picks · {slip.book} · 70% or above
          </Text>
        </View>
        <View style={styles.total}>
          <Text variant="caption" tone="secondary">
            Combined odds
          </Text>
          <Text variant="score" tone="accent">
            {slip.combinedOdds.toFixed(2)}
          </Text>
        </View>
      </View>
      {slip.legs.map((leg) => (
        <SlipRow key={leg.matchId} leg={leg} />
      ))}
      <Text variant="caption" tone="muted">
        Joint model probability {jointCopy(slip.combinedProbability)} assuming independent matches.
        {usingDemo ? ' Demo data.' : ''} Not a guarantee.
      </Text>
    </View>
  );
}

export function WeekendBoard({ showIntro = true }: { showIntro?: boolean }) {
  const { weekendBoard } = useCatalog();
  const slips = useMemo(() => {
    if (!weekendBoard) return [];
    return [weekendBoard.saturday, weekendBoard.sunday, weekendBoard.weekend].filter(
      (slip): slip is WeekendSlip => Boolean(slip && slip.legs.length >= 2),
    );
  }, [weekendBoard]);
  const tabs = slips.map((slip) => ({
    id: slip.id,
    label: slip.id === 'weekend' ? 'Both days' : slip.id === 'saturday' ? 'Saturday' : 'Sunday',
  }));
  const [selected, setSelected] = useState<string | null>(null);
  if (!slips.length) return null;
  const activeId =
    selected && slips.some((slip) => slip.id === selected) ? selected : slips[slips.length - 1].id;
  const active = slips.find((slip) => slip.id === activeId) ?? slips[0];

  return (
    <View style={styles.card}>
      {showIntro ? (
        <>
          <Text variant="h2">Weekend selections</Text>
          <Text variant="bodySmall" tone="secondary">
            All priced options at 70% or above for Saturday, Sunday, and both days together.
            One pick per match, same book. Combined odds are the product of those prices.
          </Text>
        </>
      ) : null}
      {tabs.length > 1 ? (
        <SegmentedTabs
          appearance="underline"
          accessibilityLabel="Weekend selection days"
          tabs={tabs}
          value={active.id}
          onChange={setSelected}
        />
      ) : null}
      <SlipList slip={active} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: StyleSheet.hairlineWidth,
    gap: space[12],
    padding: space[16],
  },
  slip: {
    gap: space[8],
  },
  heading: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
  copy: {
    flex: 1,
    gap: space[4],
    minWidth: 100,
  },
  total: {
    alignItems: 'flex-end',
  },
  row: {
    alignItems: 'center',
    borderBottomColor: color.border.subtle,
    borderBottomWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingVertical: space[12],
  },
  pressed: {
    backgroundColor: color.bg.hover,
  },
  crests: {
    gap: space[8],
  },
  price: {
    backgroundColor: color.accent.subtle,
    borderRadius: radius.input,
    fontVariant: ['tabular-nums'],
    padding: space[8],
  },
});
