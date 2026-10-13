import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useFocusEffect, useLocalSearchParams } from 'expo-router';

import { deleteCampaign, fetchCampaigns, isAbortError } from '@/src/api/client';
import { CampaignComposer } from '@/src/components/soccer/CampaignComposer';
import { CampaignListCard } from '@/src/components/soccer/CampaignListCard';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { CampaignCardSkeleton } from '@/src/components/ui/Skeleton';
import { SwipeToRemove } from '@/src/components/ui/SwipeToRemove';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { useBoard } from '@/src/hooks/useBoard';
import { campaignTitle, isLiveCampaign } from '@/src/lib/campaign';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { Campaign } from '@/src/types/football';

export default function CampaignsScreen() {
  const { usingDemo, reload, refresh: refreshCatalog } = useCatalog();
  const { showToast } = useToast();
  const { timeZone, isPro, ready } = useSettings();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [tab, setTab] = useState<'active' | 'history'>('active');
  const [composerOpen, setComposerOpen] = useState(false);
  const { target: presetTarget } = useLocalSearchParams<{ target?: string }>();
  const { board } = useBoard();
  const suggestions = (board?.slips ?? [])
    .filter((slip) => slip.combinedOdds)
    .map((slip) => ({ label: slip.name, value: Math.round((slip.combinedOdds ?? 0) * 100) / 100 }));
  // Arriving from a ready-made slip opens the builder with that target.
  useEffect(() => {
    if (presetTarget) setComposerOpen(true);
  }, [presetTarget]);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const loadedOnce = useRef(false);

  const retry = useCallback(() => {
    setLoading(true);
    setNonce((value) => value + 1);
  }, []);

  const refreshAll = useCallback(() => {
    setNonce((value) => value + 1);
    reload();
  }, [reload]);

  useEffect(() => {
    if (!isPro) {
      setLoading(false);
      return;
    }
    if (!ready) {
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    const announceFailure = loadedOnce.current;
    setLoadError(false);
    fetchCampaigns(controller.signal, timeZone)
      .then((payload) => {
        if (cancelled) return;
        setCampaigns(payload);
        setLoadError(false);
        setLoading(false);
        loadedOnce.current = true;
      })
      .catch((err: unknown) => {
        if (cancelled || isAbortError(err)) return;
        setLoading(false);
        setLoadError(true);
        loadedOnce.current = true;
        if (announceFailure) {
          showToast("Couldn't load campaigns", {
            tone: 'error',
            action: { label: 'Retry', onPress: retry },
          });
        }
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [isPro, nonce, ready, retry, showToast, timeZone]);

  const liveCampaigns = campaigns.filter(isLiveCampaign);
  const history = campaigns.filter((campaign) => !isLiveCampaign(campaign));

  useFocusEffect(
    useCallback(() => {
      if (!isPro || !ready || !loadedOnce.current) return undefined;
      setNonce((value) => value + 1);
      reload();
      return undefined;
    }, [isPro, ready, reload]),
  );

  const openComposer = () => setComposerOpen(true);

  return (
    <Screen
      title="Campaigns"
      subtitle="Tap a campaign to open its days."
      showDemoBanner={false}
      maxWidth={editorial.columnMax}
      onRefresh={async () => {
        const [payload] = await Promise.all([fetchCampaigns(undefined, timeZone), refreshCatalog()]);
        setCampaigns(payload);
      }}
      headerRight={
        isPro ? (
          <View style={styles.headerRight}>
            {usingDemo ? (
              <Text variant="caption" tone="muted">
                Demo data
              </Text>
            ) : null}
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Start new campaign"
              onPress={openComposer}
              style={styles.add}>
              <Icon name="add" color={color.accent.onPrimary} size={layout.iconNav} />
            </Pressable>
          </View>
        ) : null
      }>
      {!isPro ? (
        <PlanGate
          title="Pro campaigns"
          body="Create a campaign with a combined-odds target and a run length. Daily still shows compiled bookmaker prices on every match."
        />
      ) : loading && campaigns.length === 0 ? (
        <View style={styles.stack}>
          <Text variant="bodySmall" tone="secondary">
            Loading your campaigns…
          </Text>
          <CampaignCardSkeleton />
          <CampaignCardSkeleton />
        </View>
      ) : loadError && campaigns.length === 0 ? (
        <EmptyState
          title="Campaigns aren’t loading"
          body="We couldn’t refresh your campaigns. Your saved campaigns are safe; try again in a moment."
          action={<Button label="Try again" onPress={retry} />}
        />
      ) : (
        <View style={styles.stack}>
          <SegmentedTabs
            appearance="underline"
            accessibilityLabel="Campaign views"
            tabs={[
              { id: 'active', label: 'Active' },
              { id: 'history', label: 'History' },
            ]}
            value={tab}
            onChange={(id) => setTab(id as 'active' | 'history')}
          />
          {tab === 'active' ? (
            <View style={styles.list}>
              {liveCampaigns.length ? (
                liveCampaigns.map((campaign) => (
                  <CampaignListCard key={campaign.id} campaign={campaign} timeZone={timeZone} />
                ))
              ) : (
                <EmptyState
                  title="No live campaign"
                  body="Start a campaign to build a daily combination from that day’s bookmaker prices. Today and tomorrow stay open. You can run more than one at a time."
                  action={<Button label="Start campaign" onPress={openComposer} />}
                />
              )}
            </View>
          ) : history.length ? (
            <View style={styles.list}>
              {history.map((campaign) => {
                const remove = () => {
                  setRemovingId(campaign.id);
                  deleteCampaign(campaign.id)
                    .then(() => {
                      refreshAll();
                      setRemovingId(null);
                      showToast('Campaign removed', { tone: 'success' });
                    })
                    .catch(() => {
                      if (campaign.id.startsWith('campaign-demo')) {
                        setCampaigns((current) =>
                          current.filter((item) => item.id !== campaign.id),
                        );
                        setRemovingId(null);
                        showToast('Campaign removed', { tone: 'success' });
                        return;
                      }
                      setRemovingId(null);
                      showToast("Couldn't remove that campaign", { tone: 'error' });
                    });
                };
                return (
                  <SwipeToRemove
                    key={campaign.id}
                    onRemove={remove}
                    busy={removingId === campaign.id}
                    accessibilityLabel={`${campaignTitle(campaign)}, ${campaign.status}`}>
                    <CampaignListCard campaign={campaign} timeZone={timeZone} />
                  </SwipeToRemove>
                );
              })}
            </View>
          ) : (
            <EmptyState
              title="No campaign history"
              body="Stopped campaigns stay here so you can open past days. Restore from the campaign page. Swipe a campaign left to delete it."
            />
          )}
          <CampaignComposer
            visible={composerOpen}
            initialTarget={typeof presetTarget === 'string' ? presetTarget : undefined}
            suggestions={suggestions}
            onClose={() => setComposerOpen(false)}
            timeZone={timeZone}
            onCreated={() => {
              refreshAll();
              setComposerOpen(false);
              setTab('active');
              showToast('Campaign started', { tone: 'success' });
            }}
          />
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  headerRight: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
  },
  add: {
    alignItems: 'center',
    backgroundColor: color.accent.primary,
    borderRadius: radius.pill,
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  stack: {
    gap: space[16],
  },
  list: {
    gap: space[12],
  },
});
