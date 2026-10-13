import { useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, Switch, View } from 'react-native';

import { createCampaign, previewCampaign, type CampaignPreview } from '@/src/api/client';
import { GlassCard } from '@/src/components/glass/GlassCard';
import { StatusChip } from '@/src/components/glass/StatusChip';
import { Button } from '@/src/components/ui/Button';
import { FilterChip } from '@/src/components/ui/FilterChip';
import { Icon } from '@/src/components/ui/Icon';
import { Input } from '@/src/components/ui/Input';
import { Sheet } from '@/src/components/ui/Sheet';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { COMPETITIONS } from '@/src/data/demo';
import {
  buildRequest,
  clampDays,
  COPY,
  MARKET_FAMILIES,
  MAX_DAYS,
  MAX_TARGET,
  MIN_DAYS,
  MIN_TARGET,
  parseTarget,
  QUICK_TARGETS,
  startBlockReason,
  type MarketFamily,
} from '@/src/lib/campaignBuilder';
import { formatTime } from '@/src/lib/datetime';
import { useCatalog } from '@/src/store/catalog';
import { color, glass, layout, radius, space } from '@/src/theme/tokens';
import type { Campaign } from '@/src/types/football';

type CampaignComposerProps = {
  visible: boolean;
  onClose: () => void;
  timeZone: string;
  onCreated: (campaign: Campaign) => void;
  /** Opens with this target (for example from a ready-made slip). */
  initialTarget?: string;
  /** Today's achievable targets, shown as quick picks ahead of the fixed ones. */
  suggestions?: Array<{ label: string; value: number }>;
};

const MAX_PINNABLE = 8;

function formatAge(minutes: number): string {
  if (minutes < 1) return 'under a minute';
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h` : `${Math.floor(hours / 24)} days`;
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

type PreviewState =
  | { kind: 'idle' }
  | { kind: 'loading'; previous?: CampaignPreview }
  | { kind: 'failed' }
  | { kind: 'ready'; preview: CampaignPreview };

/**
 * New-campaign builder as one scrolling sheet: target, days, markets, leagues, optional
 * matches, preview. The Start button is pinned under the scroll area. Markets and leagues
 * render at once from static lists; only the preview and the match pins wait for data.
 */
export function CampaignComposer({
  visible,
  onClose,
  timeZone,
  onCreated,
  initialTarget,
  suggestions = [],
}: CampaignComposerProps) {
  const { showToast } = useToast();
  const { bundles, loading: catalogLoading } = useCatalog();
  const [targetText, setTargetText] = useState(initialTarget ?? '2.00');
  useEffect(() => {
    if (initialTarget) setTargetText(initialTarget);
  }, [initialTarget]);
  const [days, setDays] = useState(7);
  const [markets, setMarkets] = useState<MarketFamily[]>([]);
  const [competitions, setCompetitions] = useState<string[]>([]);
  const [pinned, setPinned] = useState<string[]>([]);
  const [includeEarly, setIncludeEarly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<PreviewState>({ kind: 'idle' });
  const [retry, setRetry] = useState(0);
  const cache = useRef(new Map<string, CampaignPreview>());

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
  // Static leagues are always there; anything the catalog adds is merged in.
  const leagues = useMemo(() => {
    const seen = new Map<string, string>(COMPETITIONS.map((item) => [item.id, item.name]));
    upcoming.forEach(({ match }) => seen.set(match.competition.id, match.competition.name));
    return [...seen.entries()].map(([id, name]) => ({ id, name }));
  }, [upcoming]);
  const pinnable = upcoming
    .filter(({ match }, index, list) => {
      // The catalog can list one fixture under two ids; show it once.
      const key = `${match.home.name}|${match.away.name}|${match.kickoffUtc}`;
      return (
        list.findIndex(
          (other) =>
            `${other.match.home.name}|${other.match.away.name}|${other.match.kickoffUtc}` === key,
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
            includeUnvalidated: includeEarly,
          }),
    [parsed.value, days, timeZone, markets, competitions, pinned, includeEarly],
  );
  const blockReason = startBlockReason(parsed.error, markets, includeEarly);

  // Live preview: debounced, aborted when choices change, cached per choice set.
  useEffect(() => {
    if (!visible || !request || blockReason) {
      setState({ kind: 'idle' });
      return undefined;
    }
    const key = JSON.stringify(request);
    const cached = cache.current.get(key);
    if (cached && retry === 0) {
      setState({ kind: 'ready', preview: cached });
      return undefined;
    }
    const controller = new AbortController();
    // Keep showing the last preview while the new one loads.
    setState((current) => ({
      kind: 'loading',
      previous:
        current.kind === 'ready' ? current.preview : current.kind === 'loading' ? current.previous : undefined,
    }));
    const timer = setTimeout(() => {
      previewCampaign(request, controller.signal)
        .then((result) => {
          cache.current.set(key, result);
          setState({ kind: 'ready', preview: result });
        })
        .catch(() => {
          if (!controller.signal.aborted) setState({ kind: 'failed' });
        });
    }, 800);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [request, visible, blockReason, retry]);

  const start = () => {
    if (!request || blockReason || busy) return;
    setBusy(true);
    createCampaign(request)
      .then((campaign) => {
        onCreated(campaign);
        setBusy(false);
      })
      .catch(() => {
        showToast("Couldn't start the campaign. Try again.", { tone: 'error' });
        setBusy(false);
      });
  };

  const fillsNow = state.kind === 'ready' ? state.preview.feasible : null;
  const footer = (
    <>
      {blockReason ? (
        <Text variant="caption" tone="warning" accessibilityLiveRegion="polite">
          {blockReason}
        </Text>
      ) : fillsNow === false ? (
        <Text variant="caption" tone="secondary">
          Nothing fits right now. A started campaign fills as matches and fresh prices arrive.
        </Text>
      ) : null}
      <Button
        label={
          parsed.value == null
            ? 'Enter a valid target'
            : `Start ${days}-day campaign · ${parsed.value.toFixed(2)}`
        }
        loading={busy}
        disabled={Boolean(blockReason) || !request}
        onPress={start}
      />
    </>
  );

  return (
    <Sheet visible={visible} title="New campaign" onClose={onClose} footer={footer}>
      <View style={styles.body}>
        <Text variant="bodySmall" tone="secondary">
          Set your own combined-odds target and length, then choose what the slips may be built
          from. Combined odds are the product of legs from different matches, and no leg is dropped
          to hit the target.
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
          Allowed range {MIN_TARGET.toFixed(2)} to {MAX_TARGET.toFixed(2)}. Quick picks are
          shortcuts, not limits.
        </Text>
        {suggestions.length ? (
          <>
            <Text variant="caption" tone="muted">
              Achievable today, from the ready-made slips:
            </Text>
            <View style={styles.chips}>
              {suggestions.map((item) => (
                <FilterChip
                  key={item.label}
                  label={`${item.label} ${item.value.toFixed(2)}`}
                  selected={parsed.value === item.value}
                  onPress={() => setTargetText(item.value.toFixed(2))}
                />
              ))}
            </View>
          </>
        ) : null}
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

        <Text variant="label">Markets to build from</Text>
        <Text variant="caption" tone="muted">
          Leave all off to use goals, 1X2 and BTTS. Corners and shots need the switch below.
        </Text>
        <View style={styles.chips}>
          {MARKET_FAMILIES.map((family) => (
            <FilterChip
              key={family.id}
              label={family.thin ? `${family.label} · early estimate` : family.label}
              selected={markets.includes(family.id)}
              onPress={() => setMarkets(toggle(markets, family.id))}
              accessibilityLabel={`${family.label}${family.thin ? `, ${COPY.early}` : ''}`}
            />
          ))}
        </View>
        <View style={styles.switchRow}>
          <View style={styles.flex}>
            <Text variant="label">{COPY.toggleLabel}</Text>
            <Text variant="caption" tone="muted">
              {COPY.toggleHint}
            </Text>
          </View>
          <Switch
            accessibilityLabel={COPY.toggleLabel}
            value={includeEarly}
            onValueChange={setIncludeEarly}
            trackColor={{ false: glass.fillStrong, true: color.accent.primary }}
            thumbColor={color.text.primary}
          />
        </View>

        <Text variant="label">Leagues to build from</Text>
        <Text variant="caption" tone="muted">
          Leave all off to use every league.
        </Text>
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

        <Text variant="label">Only these matches (optional)</Text>
        {pinnable.length === 0 ? (
          <Text variant="caption" tone="muted">
            {catalogLoading
              ? 'Loading upcoming matches…'
              : 'No upcoming matches for these leagues right now.'}
          </Text>
        ) : (
          <>
            <Text variant="caption" tone="muted">
              Pin matches to build only from them. If they cannot reach your target you will be
              told.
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
                    {on ? (
                      <Icon name="check" size={layout.iconControl} color={color.accent.primary} />
                    ) : null}
                  </Pressable>
                );
              })}
            </View>
          </>
        )}

        <PreviewPanel
          state={state}
          blocked={Boolean(blockReason)}
          target={parsed.value}
          onRetry={() => setRetry((value) => value + 1)}
          onUseTarget={(value) => setTargetText(value.toFixed(2))}
        />
      </View>
    </Sheet>
  );
}

function FunnelLines({ funnel }: { funnel?: CampaignPreview['funnel'] }) {
  if (!funnel) return null;
  return (
    <View style={styles.gap}>
      <Text variant="caption" tone="muted">
        {funnel.matchesWithFreshPrice} of {funnel.matches} matches on {funnel.day} have a fresh
        price; {funnel.pricesChecked} prices checked.
      </Text>
      {funnel.removed.map((item) => (
        <Text key={item.rule} variant="caption" tone="muted">
          • {item.count} {item.label}
        </Text>
      ))}
      <Text variant="caption" tone="muted">
        • {funnel.passing} picks from {funnel.passingMatches} matches pass everything.
      </Text>
    </View>
  );
}

function PreviewPanel({
  state,
  blocked,
  target,
  onRetry,
  onUseTarget,
}: {
  state: PreviewState;
  blocked: boolean;
  target: number | null;
  onRetry: () => void;
  onUseTarget: (value: number) => void;
}) {
  const shown =
    state.kind === 'ready' ? state.preview : state.kind === 'loading' ? state.previous : undefined;
  return (
    <GlassCard style={styles.preview}>
      <Text variant="h3">Preview combination</Text>
      {shown && shown.pricesNewestAgeMinutes != null ? (
        <Text variant="caption" tone={shown.pricesStale ? 'warning' : 'muted'}>
          {shown.pricesStale
            ? `Bookmaker prices are out of date (last updated ${formatAge(shown.pricesNewestAgeMinutes)} ago). They refresh automatically; try again soon.`
            : `Prices updated ${formatAge(shown.pricesNewestAgeMinutes)} ago`}
        </Text>
      ) : null}
      {blocked || state.kind === 'idle' ? (
        <Text tone="secondary">Fix the issue shown under the Start button to see what this would build.</Text>
      ) : state.kind === 'loading' && !state.previous ? (
        <Text tone="secondary" accessibilityLiveRegion="polite">
          Checking today's prices…
        </Text>
      ) : state.kind === 'failed' ? (
        <View style={styles.gap}>
          <Text tone="warning">The preview didn't load. You can still start the campaign.</Text>
          <Button label="Try preview again" variant="secondary" onPress={onRetry} />
        </View>
      ) : !shown ? null : !shown.feasible ? (
        <View style={styles.gap}>
          <StatusChip label={`Can't reach ${target?.toFixed(2)} from these choices`} tone="warn" />
          <Text tone="secondary">{shown.message}</Text>
          <FunnelLines funnel={shown.funnel} />
          {shown.closest ? (
            <View style={styles.option}>
              <StatusChip
                label={`Closest we can build: ${shown.closest.combinedOdds.toFixed(2)}`}
                tone="neutral"
              />
              {shown.closest.legs.map((leg) => (
                <Text key={`${leg.matchId}-${leg.market}-${leg.selection}`} variant="bodySmall" numberOfLines={2}>
                  {leg.label} · {leg.odds.toFixed(2)} · {leg.validated ? COPY.tested : COPY.early}
                </Text>
              ))}
              <Text variant="caption" tone="muted">
                Chance all legs win is about {Math.round(shown.closest.jointProbability * 100)}% (estimate).
              </Text>
              <Button
                label={`Use ${shown.closest.combinedOdds.toFixed(2)} as my target`}
                variant="secondary"
                onPress={() => onUseTarget(shown.closest!.combinedOdds)}
              />
            </View>
          ) : null}
          <Text variant="caption" tone="muted">
            Nothing outside your choices is added to reach the target.
          </Text>
        </View>
      ) : (
        <View style={styles.gap}>
          {shown.slips.map((slip) => (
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
                      label={leg.validated ? COPY.tested : `${COPY.early}: ${COPY.earlyHint}`}
                      tone={leg.validated ? 'good' : 'warn'}
                    />
                    <StatusChip
                      label={leg.valuePasses ? COPY.valuePasses : COPY.valueFails}
                      tone={leg.valuePasses ? 'good' : 'warn'}
                    />
                  </View>
                </View>
              ))}
              <Text variant="caption" tone="muted">
                Product of {slip.legs.length} legs from different matches. Chance all legs win is
                about {Math.round(slip.jointProbability * 100)}% (a model estimate, reduced for
                shared error; the reduction is a {shown.correlationDiscountBasis}).
              </Text>
            </View>
          ))}
          {shown.unvalidatedIncluded ? (
            <StatusChip label={`Includes early estimates: ${COPY.earlyHint}`} tone="warn" />
          ) : null}
          <Text variant="caption" tone="muted">
            {shown.note}
          </Text>
        </View>
      )}
      {state.kind === 'loading' && state.previous ? (
        <Text variant="caption" tone="muted" accessibilityLiveRegion="polite">
          Updating…
        </Text>
      ) : null}
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  body: { gap: space[12], paddingBottom: space[8] },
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
  option: {
    backgroundColor: glass.fill,
    borderRadius: radius.card,
    gap: space[8],
    padding: space[12],
  },
  gap: { gap: space[8] },
  slipHead: { alignItems: 'center', flexDirection: 'row', justifyContent: 'space-between' },
  leg: {
    borderLeftColor: color.accent.primary,
    borderLeftWidth: 2,
    gap: space[4],
    paddingLeft: space[12],
  },
});
