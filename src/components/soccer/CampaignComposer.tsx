import { useEffect, useMemo, useState } from 'react';
import { Pressable, StyleSheet, Switch, View } from 'react-native';

import { createCampaign, previewCampaign, type CampaignPreview } from '@/src/api/client';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Icon } from '@/src/components/ui/Icon';
import { Input } from '@/src/components/ui/Input';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import {
  buildRequest,
  clampDays,
  MARKET_FAMILIES,
  MAX_DAYS,
  MAX_TARGET,
  MIN_DAYS,
  MIN_TARGET,
  parseTarget,
  QUICK_TARGETS,
  usesThinMarket,
  type MarketFamily,
} from '@/src/lib/campaignBuilder';
import { formatTime } from '@/src/lib/datetime';
import { useCatalog } from '@/src/store/catalog';
import { color, glass, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

type CampaignComposerProps = {
  timeZone: string;
  plain?: boolean;
  onCreated: (campaign: Campaign) => void;
};

const MAX_PINNABLE = 8;

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

export function CampaignComposer({ timeZone, plain = false, onCreated }: CampaignComposerProps) {
  const { showToast } = useToast();
  const { bundles } = useCatalog();
  const [targetText, setTargetText] = useState('2.00');
  const [days, setDays] = useState(7);
  const [markets, setMarkets] = useState<MarketFamily[]>([]);
  const [competitions, setCompetitions] = useState<string[]>([]);
  const [pinned, setPinned] = useState<string[]>([]);
  const [includeUnvalidated, setIncludeUnvalidated] = useState(false);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<CampaignPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState(false);

  const parsed = parseTarget(targetText);
  const upcoming = useMemo(
    () =>
      bundles
        .filter(
          ({ match }) =>
            match.status === 'scheduled' && new Date(match.kickoffUtc).getTime() > Date.now(),
        )
        .sort((a, b) => a.match.kickoffUtc.localeCompare(b.match.kickoffUtc)),
    [bundles],
  );
  const leagues = useMemo(() => {
    const seen = new Map<string, string>();
    upcoming.forEach(({ match }) => seen.set(match.competition.id, match.competition.name));
    return [...seen.entries()].map(([id, name]) => ({ id, name }));
  }, [upcoming]);
  const pinnable = upcoming
    .filter(({ match }, index, list) => {
      // The catalog can list one fixture under two ids; show it once.
      const key = `${match.home.name}|${match.away.name}|${match.kickoffUtc}`;
      return (
        list.findIndex(
          (other) => `${other.match.home.name}|${other.match.away.name}|${other.match.kickoffUtc}` === key,
        ) === index
      );
    })
    .filter(({ match }) => !competitions.length || competitions.includes(match.competition.id))
    .slice(0, MAX_PINNABLE);

  const request = useMemo(
    () =>
      parsed.value == null
        ? null
        : buildRequest({
            target: parsed.value,
            days,
            timeZone,
            markets,
            competitions,
            pinnedMatchIds: pinned,
            includeUnvalidated,
          }),
    [parsed.value, days, timeZone, markets, competitions, pinned, includeUnvalidated],
  );

  // Live preview: debounced so typing a target does not fire a request per keystroke.
  useEffect(() => {
    if (!request) {
      setPreview(null);
      return undefined;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setPreviewing(true);
      setPreviewError(false);
      previewCampaign(request, controller.signal)
        .then((result) => {
          setPreview(result);
          setPreviewing(false);
        })
        .catch(() => {
          if (controller.signal.aborted) return;
          setPreviewError(true);
          setPreviewing(false);
        });
    }, 600);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [request]);

  const thinWithoutToggle = usesThinMarket(markets) && !includeUnvalidated;

  return (
    <View style={plain ? styles.plain : styles.card}>
      {plain ? null : <Text variant="h3">New campaign</Text>}
      <Text variant="bodySmall" tone="secondary">
        Set your own combined-odds target and length, then choose what the slips may be built from.
        Combined odds are the product of legs from different matches, and no leg is dropped to hit
        the target.
      </Text>

      <Input
        label="Target combined odds"
        value={targetText}
        onChangeText={setTargetText}
        keyboardType="decimal-pad"
        placeholder="2.00"
        accessibilityHint={`Any value from ${MIN_TARGET.toFixed(2)} to ${MAX_TARGET.toFixed(2)}`}
        error={parsed.error ?? undefined}
      />
      <Text variant="caption" tone="muted">
        Allowed range {MIN_TARGET.toFixed(2)} to {MAX_TARGET.toFixed(2)}. Quick picks are shortcuts,
        not limits.
      </Text>
      <View style={styles.chips}>
        {QUICK_TARGETS.map((value) => (
          <FilterChip
            key={value}
            label={value.toFixed(2)}
            selected={parsed.value === value}
            onPress={() => setTargetText(value.toFixed(2))}
            accessibilityLabel={`Use target ${value.toFixed(2)}`}
          />
        ))}
      </View>

      <Text variant="label">Days to run</Text>
      <View style={styles.stepper}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Fewer days"
          disabled={days <= MIN_DAYS}
          onPress={() => setDays(clampDays(days - 1))}
          style={[styles.step, days <= MIN_DAYS && styles.stepOff]}>
          <Icon name="minus" size={layout.iconNav} color={color.text.primary} />
        </Pressable>
        <Text accessibilityLiveRegion="polite" style={styles.stepValue}>
          {days} {days === 1 ? 'day' : 'days'}
        </Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="More days"
          disabled={days >= MAX_DAYS}
          onPress={() => setDays(clampDays(days + 1))}
          style={[styles.step, days >= MAX_DAYS && styles.stepOff]}>
          <Icon name="add" size={layout.iconNav} color={color.text.primary} />
        </Pressable>
      </View>

      <Text variant="label">Build from: markets</Text>
      <Text variant="caption" tone="muted">
        Leave all off to use every validated market.
      </Text>
      <View style={styles.chips}>
        {MARKET_FAMILIES.map((family) => (
          <FilterChip
            key={family.id}
            label={family.thin ? `${family.label} · unvalidated` : family.label}
            selected={markets.includes(family.id)}
            onPress={() => setMarkets(toggle(markets, family.id))}
            accessibilityLabel={`${family.label}${family.thin ? ', unvalidated market' : ''}`}
          />
        ))}
      </View>
      <View style={styles.switchRow}>
        <View style={styles.flex}>
          <Text variant="label">Include unvalidated markets</Text>
          <Text variant="caption" tone="muted">
            Off by default. Corners and shots have too little history to be validated, so their
            probabilities are not evidence of an edge.
          </Text>
        </View>
        <Switch
          accessibilityLabel="Include unvalidated markets"
          value={includeUnvalidated}
          onValueChange={setIncludeUnvalidated}
          trackColor={{ false: glass.fillStrong, true: color.accent.primary }}
          thumbColor={color.text.primary}
        />
      </View>
      {thinWithoutToggle ? (
        <StatusChip label="Corners and shots stay out until the toggle is on" tone="warn" />
      ) : null}

      {leagues.length > 0 ? (
        <>
          <Text variant="label">Build from: leagues</Text>
          <View style={styles.chips}>
            {leagues.map((league) => (
              <FilterChip
                key={league.id}
                label={league.name}
                selected={competitions.includes(league.id)}
                onPress={() => setCompetitions(toggle(competitions, league.id))}
              />
            ))}
          </View>
        </>
      ) : null}

      {pinnable.length > 0 ? (
        <>
          <Text variant="label">Only these matches (optional)</Text>
          <Text variant="caption" tone="muted">
            Pin matches to build only from them. If they cannot reach your target you will be told.
          </Text>
          <View style={styles.pinList}>
            {pinnable.map(({ match }) => {
              const on = pinned.includes(match.id);
              return (
                <Pressable
                  key={match.id}
                  accessibilityRole="button"
                  accessibilityState={{ selected: on }}
                  accessibilityLabel={`${match.home.name} versus ${match.away.name}`}
                  onPress={() => setPinned(toggle(pinned, match.id))}
                  style={[styles.pin, on && styles.pinOn]}>
                  <View style={styles.flex}>
                    <Text variant="bodySmall" numberOfLines={2}>
                      {match.home.name} v {match.away.name}
                    </Text>
                    <Text variant="caption" tone="muted">
                      {match.competition.name} · {formatTime(match.kickoffUtc, timeZone)}
                    </Text>
                  </View>
                  {on ? <Icon name="check" size={layout.iconControl} color={color.accent.primary} /> : null}
                </Pressable>
              );
            })}
          </View>
        </>
      ) : null}

      <PreviewPanel
        preview={preview}
        loading={previewing}
        failed={previewError}
        hasTarget={Boolean(request)}
        target={parsed.value}
      />

      <Button
        label={
          parsed.value == null
            ? 'Enter a valid target'
            : `Start ${days}-day campaign · ${parsed.value.toFixed(2)}`
        }
        loading={busy}
        disabled={!request}
        onPress={() => {
          if (!request) return;
          setBusy(true);
          createCampaign(request)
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

function PreviewPanel({
  preview,
  loading,
  failed,
  hasTarget,
  target,
}: {
  preview: CampaignPreview | null;
  loading: boolean;
  failed: boolean;
  hasTarget: boolean;
  target: number | null;
}) {
  return (
    <GlassCard style={styles.preview}>
      <Text variant="h3">Preview combination</Text>
      {!hasTarget ? (
        <Text tone="secondary">Enter a valid target to see what it would build.</Text>
      ) : failed ? (
        <Text tone="warning">Preview unavailable right now. You can still start the campaign.</Text>
      ) : loading && !preview ? (
        <Text tone="secondary">Building preview from current prices…</Text>
      ) : preview && !preview.feasible ? (
        <View style={styles.gap}>
          <StatusChip label="Target cannot be hit from these choices" tone="warn" />
          <Text tone="secondary">{preview.message}</Text>
          <Text variant="caption" tone="muted">
            Nothing outside your choices is added to reach {target?.toFixed(2)}.
          </Text>
        </View>
      ) : preview ? (
        <View style={styles.gap}>
          {preview.slips.map((slip) => (
            <View key={slip.day} style={styles.gap}>
              <View style={styles.slipHead}>
                <Text variant="label">{slip.day}</Text>
                <Text variant="label" tone="accent">
                  {slip.combinedOdds.toFixed(2)} combined
                </Text>
              </View>
              {slip.legs.map((leg) => (
                <View key={`${leg.matchId}-${leg.market}-${leg.selection}`} style={styles.leg}>
                  <Text variant="bodySmall" numberOfLines={2}>
                    {leg.label}
                  </Text>
                  <Text variant="caption" tone="secondary">
                    {leg.book} {leg.odds.toFixed(2)} · model {Math.round(leg.probability * 100)}%
                  </Text>
                  <View style={styles.chips}>
                    <StatusChip
                      label={leg.validated ? 'Validated' : 'Unvalidated'}
                      tone={leg.validated ? 'good' : 'warn'}
                    />
                    <StatusChip
                      label={leg.valuePasses ? 'Value passes' : 'Value does not pass'}
                      tone={leg.valuePasses ? 'good' : 'warn'}
                    />
                  </View>
                </View>
              ))}
              <Text variant="caption" tone="muted">
                Product of {slip.legs.length} legs from different matches. Chance all legs win about{' '}
                {Math.round(slip.jointProbability * 100)}% (model estimate, discounted for shared
                error; the discount is a {preview.correlationDiscountBasis}).
              </Text>
            </View>
          ))}
          {preview.unvalidatedIncluded ? (
            <StatusChip label="Includes unvalidated markets" tone="warn" />
          ) : null}
          <Text variant="caption" tone="muted">
            {preview.note}
          </Text>
        </View>
      ) : null}
      {loading && preview ? (
        <Text variant="caption" tone="muted">
          Updating…
        </Text>
      ) : null}
    </GlassCard>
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
  plain: { gap: space[12] },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space[8] },
  stepper: { alignItems: 'center', flexDirection: 'row', gap: space[16] },
  step: {
    alignItems: 'center',
    backgroundColor: glass.fillStrong,
    borderRadius: radius.pill,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  stepOff: { opacity: 0.4 },
  stepValue: { color: color.text.primary, fontSize: 18, minWidth: 80, textAlign: 'center' },
  switchRow: { alignItems: 'center', flexDirection: 'row', gap: space[12] },
  flex: { flex: 1 },
  pinList: { gap: space[8] },
  pin: {
    alignItems: 'center',
    backgroundColor: glass.fill,
    borderColor: glass.border,
    borderRadius: radius.card,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[8],
    minHeight: layout.touch,
    paddingHorizontal: space[12],
    paddingVertical: space[8],
  },
  pinOn: { borderColor: color.accent.primary },
  preview: { gap: space[8] },
  gap: { gap: space[8] },
  slipHead: { alignItems: 'center', flexDirection: 'row', justifyContent: 'space-between' },
  leg: {
    borderLeftColor: color.accent.primary,
    borderLeftWidth: 2,
    gap: space[4],
    paddingLeft: space[12],
  },
});
