import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useFocusEffect } from 'expo-router';

import { deleteCampaign, fetchCampaigns, isAbortError, restoreCampaign, stopCampaign } from '@/src/api/client';
import { CampaignComposer } from '@/src/components/soccer/CampaignComposer';
import { CampaignDayBoard } from '@/src/components/soccer/CampaignDayBoard';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Sheet } from '@/src/components/ui/Sheet';
import { CampaignCardSkeleton } from '@/src/components/ui/Skeleton';
import { SwipeToRemove } from '@/src/components/ui/SwipeToRemove';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { campaignNeedsResultRefresh, campaignTitle, isLiveCampaign } from '@/src/lib/campaign';
import { useUnseenCampaignWin } from '@/src/lib/campaignCelebrate';
import { formatCampaignRange } from '@/src/lib/datetime';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { Campaign } from '@/src/types/football';

export default function CampaignsScreen() {
  const { usingDemo, reload } = useCatalog();
  const { showToast } = useToast();
  const { timeZone, isPro, ready } = useSettings();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [tab, setTab] = useState<'active' | 'history'>('active');
  const [composerOpen, setComposerOpen] = useState(false);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState(false);
  const [openHistoryId, setOpenHistoryId] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [restoringId, setRestoringId] = useState<string | null>(null);

  const [actionsCampaignId, setActionsCampaignId] = useState<string | null>(null);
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
    // The opening fetch shows its own loading and error states, so only a
    // manual retry or refresh raises a toast.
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
  const needsLiveResults = liveCampaigns.some(campaignNeedsResultRefresh);
  const { win, dismiss } = useUnseenCampaignWin(tab === 'active' ? liveCampaigns : []);

  useFocusEffect(
    useCallback(() => {
      if (!isPro || !ready || !loadedOnce.current) return undefined;
      setNonce((value) => value + 1);
      reload();
      return undefined;
    }, [isPro, ready, reload]),
  );

  useEffect(() => {
    if (!needsLiveResults || !isPro || !ready) return undefined;
    const timer = setInterval(() => {
      setNonce((value) => value + 1);
      reload();
    }, 20000);
    return () => clearInterval(timer);
  }, [isPro, needsLiveResults, ready, reload]);

  const actionsCampaign =
    liveCampaigns.find((campaign) => campaign.id === actionsCampaignId) ?? liveCampaigns[0] ?? null;

  const openComposer = () => {
    setActionsOpen(false);
    setConfirmStop(false);
    setActionsCampaignId(null);
    setComposerOpen(true);
  };

  const openActions = (campaignId: string) => {
    setActionsCampaignId(campaignId);
    setConfirmStop(false);
    setActionsOpen(true);
  };

  return (
    <Screen
      title="Campaigns"
      subtitle="Daily combinations, one day at a time."
      showDemoBanner={false}
      maxWidth={editorial.columnMax}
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
          {win ? <CampaignDayWon campaign={win.campaign} day={win.day} onDone={dismiss} /> : null}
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
            liveCampaigns.length ? (
              <View style={styles.liveStack}>
                {liveCampaigns.map((campaign) => (
                  <View key={campaign.id} style={styles.liveBlock}>
                    <CampaignDayBoard
                      campaign={campaign}
                      timeZone={timeZone}
                      onMore={() => openActions(campaign.id)}
                      revealDayIndex={win?.campaign.id === campaign.id ? win.day.dayIndex : undefined}
                    />
                  </View>
                ))}
              </View>
            ) : (
              <EmptyState
                title="No live campaign"
                body="Start a campaign to build a daily combination from that day’s bookmaker prices. Today and tomorrow stay open. You can run more than one at a time."
                action={<Button label="Start campaign" onPress={openComposer} />}
              />
            )
          ) : history.length ? (
            <View style={styles.history}>
              {history.map((campaign) => {
                const open = openHistoryId === campaign.id;
                const range = campaign.startDate
                  ? formatCampaignRange(campaign.startDate, campaign.days, timeZone)
                  : null;
                const remove = () => {
                  setRemovingId(campaign.id);
                  deleteCampaign(campaign.id)
                    .then(() => {
                      if (openHistoryId === campaign.id) setOpenHistoryId(null);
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
                  <View style={styles.historyCard}>
                    <Text variant="h3">{campaignTitle(campaign)}</Text>
                    <Text variant="bodySmall" tone="secondary">
                      {range ? `${range} · ` : ''}
                      Target {(campaign.targetOdds ?? 2).toFixed(2)} ·{' '}
                      {campaign.status === 'stopped'
                        ? 'Stopped'
                        : campaign.status === 'lost'
                          ? 'Lost'
                          : campaign.status === 'complete'
                            ? 'Complete'
                            : campaign.status}
                    </Text>
                    <View style={styles.historyActions}>
                      <Button
                        label={open ? 'Hide days' : 'View days'}
                        variant="secondary"
                        compact
                        onPress={() => setOpenHistoryId(open ? null : campaign.id)}
                      />
                      {campaign.status === 'stopped' ? (
                        <Button
                          label="Restore"
                          variant="secondary"
                          compact
                          loading={restoringId === campaign.id}
                          onPress={() => {
                            setRestoringId(campaign.id);
                            restoreCampaign(campaign.id, timeZone)
                              .then(() => {
                                if (openHistoryId === campaign.id) setOpenHistoryId(null);
                                setRestoringId(null);
                                setTab('active');
                                refreshAll();
                                showToast('Campaign restored', { tone: 'success' });
                              })
                              .catch(() => {
                                if (campaign.id.startsWith('campaign-demo')) {
                                  setCampaigns((current) =>
                                    current.map((item) =>
                                      item.id === campaign.id ? { ...item, status: 'live' } : item,
                                    ),
                                  );
                                  setRestoringId(null);
                                  setTab('active');
                                  showToast('Campaign restored', { tone: 'success' });
                                  return;
                                }
                                setRestoringId(null);
                                showToast("Couldn't restore that campaign", { tone: 'error' });
                              });
                          }}
                        />
                      ) : null}
                    </View>
                    {open ? (
                      <CampaignDayBoard campaign={campaign} timeZone={timeZone} manageable={false} />
                    ) : null}
                  </View>
                  </SwipeToRemove>
                );
              })}
            </View>
          ) : (
            <EmptyState
              title="No campaign history"
              body="Stopped campaigns stay here so you can review past days. Restore brings a stopped campaign back to Active alongside any others still running. Swipe a campaign left to delete it."
            />
          )}
          <Sheet
            visible={actionsOpen}
            title="Campaign"
            onClose={() => {
              setActionsOpen(false);
              setConfirmStop(false);
              setActionsCampaignId(null);
            }}>
            {actionsCampaign ? (
              <View style={styles.actions}>
                <Button label="Start another campaign" onPress={openComposer} />
                {confirmStop ? (
                  <>
                    <Text variant="bodySmall" tone="warning">
                      Stop {campaignTitle(actionsCampaign)}? Other live campaigns keep running. Past
                      days stay in history.
                    </Text>
                    <Button
                      label="Stop campaign"
                      variant="destructive"
                      loading={busy}
                      onPress={() => {
                        const id = actionsCampaign.id;
                        setBusy(true);
                        stopCampaign(id, timeZone)
                          .then(() => {
                            refreshAll();
                            setActionsOpen(false);
                            setConfirmStop(false);
                            setActionsCampaignId(null);
                            setBusy(false);
                            setTab('history');
                            showToast('Campaign stopped', { tone: 'success' });
                          })
                          .catch(() => {
                            if (id.startsWith('campaign-demo')) {
                              setCampaigns((current) =>
                                current.map((item) =>
                                  item.id === id ? { ...item, status: 'stopped' } : item,
                                ),
                              );
                              setActionsOpen(false);
                              setConfirmStop(false);
                              setActionsCampaignId(null);
                              setBusy(false);
                              setTab('history');
                              showToast('Campaign stopped', { tone: 'success' });
                              return;
                            }
                            setBusy(false);
                            showToast("Couldn't stop the campaign", { tone: 'error' });
                          });
                      }}
                    />
                    <Button label="Keep running" variant="tertiary" onPress={() => setConfirmStop(false)} />
                  </>
                ) : (
                  <Button label="Stop campaign" variant="destructive" onPress={() => setConfirmStop(true)} />
                )}
              </View>
            ) : null}
          </Sheet>
          <Sheet
            visible={composerOpen}
            title="New campaign"
            onClose={() => setComposerOpen(false)}>
            <CampaignComposer
              timeZone={timeZone}
              plain
              onCreated={() => {
                refreshAll();
                setComposerOpen(false);
                setConfirmStop(false);
                setTab('active');
                showToast('Campaign started', { tone: 'success' });
              }}
            />
          </Sheet>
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
  liveStack: {
    gap: space[32],
  },
  liveBlock: {
    gap: space[16],
  },
  actions: {
    gap: space[8],
  },
  history: {
    gap: space[12],
  },
  historyCard: {
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.card,
    borderWidth: 1,
    gap: space[8],
    padding: space[16],
  },
  historyActions: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: space[8],
  },
});
