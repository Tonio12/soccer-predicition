import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { deleteCampaign, fetchCampaigns, restoreCampaign, stopCampaign } from '@/src/api/client';
import { CampaignComposer } from '@/src/components/soccer/CampaignComposer';
import { CampaignDayBoard } from '@/src/components/soccer/CampaignDayBoard';
import { CampaignHero } from '@/src/components/soccer/CampaignHero';
import { CampaignLegRow } from '@/src/components/soccer/CampaignLegRow';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { SegmentedTabs } from '@/src/components/ui/SegmentedTabs';
import { Sheet } from '@/src/components/ui/Sheet';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { campaignDays, campaignTitle, dayStatusCopy, dayStatusTone, isLiveCampaign } from '@/src/lib/campaign';
import { formatCampaignRange, formatDateHeading, isoFromDateKey } from '@/src/lib/datetime';
import { color, editorial, layout, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { Campaign } from '@/src/types/football';

export default function CampaignsScreen() {
  const { usingDemo, reload } = useCatalog();
  const { showToast } = useToast();
  const { timeZone, isPro } = useSettings();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);
  const [tab, setTab] = useState<'active' | 'history'>('active');
  const [composerOpen, setComposerOpen] = useState(false);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState(false);
  const [openHistoryId, setOpenHistoryId] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [restoringId, setRestoringId] = useState<string | null>(null);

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
    const controller = new AbortController();
    fetchCampaigns(controller.signal, timeZone)
      .then((payload) => {
        setCampaigns(payload);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setLoading(false);
        showToast("Couldn't load campaigns", {
          tone: 'error',
          action: { label: 'Retry', onPress: retry },
        });
      });
    return () => controller.abort();
  }, [isPro, nonce, retry, showToast, timeZone]);

  const live = campaigns.find(isLiveCampaign) ?? null;
  const history = campaigns.filter((campaign) => !isLiveCampaign(campaign));

  const openComposer = () => {
    setActionsOpen(false);
    setConfirmStop(false);
    setComposerOpen(true);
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
      ) : loading ? (
        <Text variant="body" tone="secondary">
          Loading campaigns…
        </Text>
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
            live ? (
              <>
                <CampaignHero
                  campaign={live}
                  timeZone={timeZone}
                  onMore={() => {
                    setConfirmStop(false);
                    setActionsOpen(true);
                  }}
                />
                <CampaignDayBoard campaign={live} timeZone={timeZone} />
              </>
            ) : (
              <EmptyState
                title="No live campaign"
                body="Start a campaign to build a daily combination from that day’s bookmaker prices. Today and tomorrow stay open."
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
                return (
                  <View key={campaign.id} style={styles.historyCard}>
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
                                      item.id === campaign.id
                                        ? { ...item, status: 'live' }
                                        : item.status === 'live' || item.status === 'open'
                                          ? { ...item, status: 'stopped' }
                                          : item,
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
                      <Button
                        label="Remove"
                        variant="tertiary"
                        compact
                        loading={removingId === campaign.id}
                        onPress={() => {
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
                                setCampaigns((current) => current.filter((item) => item.id !== campaign.id));
                                setRemovingId(null);
                                showToast('Campaign removed', { tone: 'success' });
                                return;
                              }
                              setRemovingId(null);
                              showToast("Couldn't remove that campaign", { tone: 'error' });
                            });
                        }}
                      />
                    </View>
                    {open
                      ? campaignDays(campaign).map((day) => (
                          <View key={day.dayIndex} style={styles.historyDay}>
                            <Text variant="label">
                              Day {day.dayIndex}
                              {day.date
                                ? ` · ${formatDateHeading(isoFromDateKey(day.date), timeZone)}`
                                : ''}
                            </Text>
                            <Text variant="caption" tone={dayStatusTone(day.status)}>
                              {dayStatusCopy(day.status)}
                              {day.combinedOdds != null
                                ? ` · combined ${day.combinedOdds.toFixed(2)}`
                                : ''}
                            </Text>
                            {day.legs.length ? (
                              day.legs.map((leg) => (
                                <CampaignLegRow
                                  key={`${leg.dayIndex}-${leg.matchId}`}
                                  leg={leg}
                                  book={day.book ?? campaign.book}
                                />
                              ))
                            ) : (
                              <Text variant="bodySmall" tone="secondary">
                                No priced combination that day.
                              </Text>
                            )}
                          </View>
                        ))
                      : null}
                  </View>
                );
              })}
            </View>
          ) : (
            <EmptyState
              title="No campaign history"
              body="Stopped campaigns stay here so you can review past days. Restore brings a stopped campaign back to Active (and stops any live one). Removing deletes it."
            />
          )}
          <Sheet
            visible={actionsOpen}
            title="Campaign"
            onClose={() => {
              setActionsOpen(false);
              setConfirmStop(false);
            }}>
            {live ? (
              <View style={styles.actions}>
                <Button label="Start new campaign" onPress={openComposer} />
                {confirmStop ? (
                  <>
                    <Text variant="bodySmall" tone="warning">
                      Stop this campaign? Home will no longer show its combination. Past days stay in
                      history.
                    </Text>
                    <Button
                      label="Stop campaign"
                      variant="destructive"
                      loading={busy}
                      onPress={() => {
                        setBusy(true);
                        stopCampaign(live.id, timeZone)
                          .then(() => {
                            refreshAll();
                            setActionsOpen(false);
                            setConfirmStop(false);
                            setBusy(false);
                            setTab('history');
                            showToast('Campaign stopped', { tone: 'success' });
                          })
                          .catch(() => {
                            if (live.id.startsWith('campaign-demo')) {
                              setCampaigns((current) =>
                                current.map((item) =>
                                  item.id === live.id ? { ...item, status: 'stopped' } : item,
                                ),
                              );
                              setActionsOpen(false);
                              setConfirmStop(false);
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
            title={live ? 'Replace campaign' : 'New campaign'}
            onClose={() => setComposerOpen(false)}>
            <CampaignComposer
              timeZone={timeZone}
              replacing={Boolean(live)}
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
  historyDay: {
    borderTopColor: color.border.subtle,
    borderTopWidth: 1,
    gap: space[8],
    paddingTop: space[12],
  },
});
