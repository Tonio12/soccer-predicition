import { useCallback, useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { deleteCampaign, fetchCampaigns, stopCampaign } from '@/src/api/client';
import { CampaignComposer } from '@/src/components/soccer/CampaignComposer';
import { CampaignSummary } from '@/src/components/soccer/CampaignSummary';
import { CampaignTrack } from '@/src/components/soccer/CampaignTrack';
import { PlanGate } from '@/src/components/soccer/PlanGate';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { ErrorState } from '@/src/components/ui/ErrorState';
import { Screen } from '@/src/components/ui/Screen';
import { Sheet } from '@/src/components/ui/Sheet';
import { Text } from '@/src/components/ui/Text';
import { buildDemoCampaigns } from '@/src/data/demo';
import { formatDateHeading, isoFromDateKey } from '@/src/lib/datetime';
import { color, radius, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { Campaign } from '@/src/types/football';

function isLive(campaign: Campaign) {
  return campaign.status === 'live' || campaign.status === 'open';
}

function historyLine(campaign: Campaign, timeZone: string) {
  const started = campaign.startDate
    ? `Started ${formatDateHeading(isoFromDateKey(campaign.startDate), timeZone)}`
    : 'Stopped';
  const filled = campaign.track?.filter((day) => day.legs.length).length ?? 0;
  return `${started} · target ${(campaign.targetOdds ?? 2).toFixed(2)} · ${filled} of ${campaign.days} days filled`;
}

export default function CampaignsScreen() {
  const { usingDemo, reload } = useCatalog();
  const { timeZone, isPro } = useSettings();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);
  const [composerOpen, setComposerOpen] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState(false);
  const [openHistoryId, setOpenHistoryId] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);

  const retry = useCallback(() => {
    setLoading(true);
    setError(null);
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
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setCampaigns(usingDemo ? buildDemoCampaigns() : []);
        setError('Could not reach the prediction API.');
        setLoading(false);
      });
    return () => controller.abort();
  }, [isPro, nonce, timeZone, usingDemo]);

  const live = campaigns.find(isLive) ?? null;
  const history = campaigns.filter((campaign) => !isLive(campaign));

  return (
    <Screen title="Campaigns" subtitle="Start, stop, or replace a daily combination run">
      {!isPro ? (
        <PlanGate
          title="Pro campaigns"
          body="Create a campaign with a combined-odds target and a run length. Daily still shows compiled bookmaker prices on every match."
        />
      ) : loading ? (
        <Text variant="body" tone="secondary">
          Loading campaigns…
        </Text>
      ) : error && campaigns.length === 0 && !usingDemo ? (
        <ErrorState body={error} onRetry={retry} />
      ) : (
        <View style={styles.stack}>
          {error ? (
            <Text variant="body" tone="danger">
              {error}
            </Text>
          ) : null}
          {live ? (
            <>
              <CampaignSummary campaign={live} interactive={false} />
              <Text variant="bodySmall" tone="secondary">
                These are bookmaker prices. This app does not take a stake and never presents a pick as
                guaranteed.
              </Text>
              <View style={styles.actions}>
                <Button label="Start new campaign" onPress={() => setComposerOpen(true)} />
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
                            setConfirmStop(false);
                            setBusy(false);
                          })
                          .catch(() => {
                            if (live.id.startsWith('campaign-demo')) {
                              setCampaigns((current) =>
                                current.map((item) =>
                                  item.id === live.id ? { ...item, status: 'stopped' } : item,
                                ),
                              );
                              setConfirmStop(false);
                              setBusy(false);
                              return;
                            }
                            setError('Could not stop the campaign.');
                            setBusy(false);
                          });
                      }}
                    />
                    <Button label="Keep running" variant="tertiary" onPress={() => setConfirmStop(false)} />
                  </>
                ) : (
                  <Button label="Stop campaign" variant="destructive" onPress={() => setConfirmStop(true)} />
                )}
              </View>
              <CampaignTrack campaign={live} timeZone={timeZone} compact framed />
            </>
          ) : (
            <EmptyState
              title="No live campaign"
              body="Start a campaign to build a daily combination from that day’s bookmaker prices. Day 1 uses remaining matches today, or tomorrow if today is finished."
              action={<Button label="Start campaign" onPress={() => setComposerOpen(true)} />}
            />
          )}
          {history.length ? (
            <View style={styles.history}>
              <Text variant="h3">Stopped campaigns</Text>
              {history.map((campaign) => {
                const open = openHistoryId === campaign.id;
                return (
                  <View key={campaign.id} style={styles.historyCard}>
                    <Text variant="label">{campaign.name}</Text>
                    <Text variant="bodySmall" tone="secondary">
                      {historyLine(campaign, timeZone)}
                    </Text>
                    <View style={styles.historyActions}>
                      <Button
                        label={open ? 'Hide days' : 'View days'}
                        variant="secondary"
                        compact
                        onPress={() => setOpenHistoryId(open ? null : campaign.id)}
                      />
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
                            })
                            .catch(() => {
                              if (campaign.id.startsWith('campaign-demo')) {
                                setCampaigns((current) => current.filter((item) => item.id !== campaign.id));
                                setRemovingId(null);
                                return;
                              }
                              setError('Could not remove that campaign.');
                              setRemovingId(null);
                            });
                        }}
                      />
                    </View>
                    {open ? <CampaignTrack campaign={campaign} timeZone={timeZone} compact framed={false} /> : null}
                  </View>
                );
              })}
            </View>
          ) : null}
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
              }}
            />
          </Sheet>
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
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
});
