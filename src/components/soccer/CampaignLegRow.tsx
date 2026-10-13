import { displayTeamName } from '@/src/lib/teamNames';
import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { TickPop } from '@/src/components/celebrate/TickPop';
import { Crest } from '@/src/components/ui/Crest';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { legStatusCopy, legStatusTone, parseFixture } from '@/src/lib/campaign';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import type { CampaignLeg } from '@/src/types/football';

type CampaignLegRowProps = {
  leg: CampaignLeg;
  book?: string | null;
};

export function CampaignLegRow({ leg, book }: CampaignLegRowProps) {
  const router = useRouter();
  const { getBundle } = useCatalog();
  const bundle = getBundle(leg.matchId);
  const parsed = parseFixture(leg.label);
  const home = bundle?.match.home.name ?? parsed.home;
  const away = bundle?.match.away.name ?? parsed.away;
  const pick = parsed.pick;
  const probability = Number.isFinite(leg.probability) ? Math.round(leg.probability * 100) : null;

  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={`${home} vs ${away}. ${pick} · ${leg.fairOdds.toFixed(2)}. ${probability != null ? `${probability}% model probability` : 'Model probability unavailable'}`}
      onPress={() => router.push(`/match/${leg.matchId}`)}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
        <View style={styles.crests}>
          <Crest name={home} uri={bundle?.match.home.crestUrl} size={layout.crestCard} />
          <Crest name={away} uri={bundle?.match.away.crestUrl} size={layout.crestCard} />
        </View>
        <View style={styles.copy}>
          <Text variant="label" numberOfLines={2}>
            {displayTeamName(home)}{'\n'}{displayTeamName(away)}
          </Text>
          <Text variant="bodySmall" numberOfLines={2}>
            {pick}
          </Text>
          <Text variant="caption" tone="secondary">
            {book ?? 'Bookmaker unavailable'}
            {probability != null ? ` · ${probability}% model probability` : ' · Model probability unavailable'}
          </Text>
        </View>
        <View style={styles.meta}>
          <View style={styles.price}>
            <View style={styles.odds}>
              <Text variant="h3" tone="accent" style={styles.tabular}>
                {leg.fairOdds.toFixed(2)}
              </Text>
            </View>
            <View style={styles.statusRow}>
              {leg.status === 'won' ? <TickPop /> : null}
              <Text variant="caption" tone={legStatusTone(leg.status)}>
                {legStatusCopy(leg.status)}
              </Text>
            </View>
          </View>
        <Icon name="chevron" color={color.text.muted} size={layout.iconControl} />
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'nowrap',
    gap: space[8],
    minHeight: layout.touch,
    paddingVertical: space[12],
  },
  pressed: {
    backgroundColor: color.bg.hover,
  },
  crests: {
    alignItems: 'center',
    flexDirection: 'column',
    flexShrink: 0,
    gap: space[4],
  },
  copy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  meta: {
    alignItems: 'center',
    flexDirection: 'row',
    flexShrink: 0,
    gap: space[4],
  },
  price: {
    alignItems: 'flex-end',
    gap: space[4],
  },
  statusRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  odds: {
    backgroundColor: color.accent.subtle,
    borderRadius: radius.input,
    paddingHorizontal: space[8],
    paddingVertical: space[4],
  },
  tabular: {
    fontVariant: ['tabular-nums'],
  },
});
