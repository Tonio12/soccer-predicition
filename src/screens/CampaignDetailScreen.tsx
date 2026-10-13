import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter, useFocusEffect } from 'expo-router';

import {
  deleteCampaign,
  fetchCampaigns,
  isAbortError,
  restoreCampaign,
  stopCampaign,
} from '@/src/api/client';
import { CampaignDayBoard } from '@/src/components/soccer/CampaignDayBoard';
import { CampaignDayWon } from '@/src/components/soccer/CampaignDayWon';
import { Button } from '@/src/components/ui/Button';
import { EmptyState } from '@/src/components/ui/EmptyState';
import { Icon } from '@/src/components/ui/Icon';
import { Screen } from '@/src/components/ui/Screen';
import { Sheet } from '@/src/components/ui/Sheet';
import { CampaignCardSkeleton } from '@/src/components/ui/Skeleton';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import {
  campaignNeedsResultRefresh,
  campaignTitle,
  isLiveCampaign,
} from '@/src/lib/campaign';
import { useUnseenCampaignWin } from '@/src/lib/campaignCelebrate';
import { campaignDays, dayIsWon } from '@/src/lib/campaign';
import { color, editorial, layout, space } from '@/src/theme/tokens';
import { useCatalog } from '@/src/store/catalog';
import { useSettings } from '@/src/store/settings';
import type { Campaign } from '@/src/types/football';

export default function CampaignDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { reload } = useCatalog();
  const { showToast } = useToast();
  const { timeZone, isPro, ready } = useSettings();
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [replaying, setReplaying] = useState(false);
  const campaignId = typeof id === 'string' ? decodeURIComponent(id) : '';

  const retry = useCallback(() => {
    setLoading(true);
    setNonce((value) => value + 1);
  }, []);

  useEffect(() => {
    if (!isPro || !ready || !campaignId) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    setLoadError(false);
    fetchCampaigns(controller.signal, timeZone)
      .then((payload) => {
        if (cancelled) return;
        const next = payload.find((item) => item.id === campaignId) ?? null;
        setCampaign(next);
        setLoadError(false);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled || isAbortError(err)) return;
        setLoading(false);
        setLoadError(true);
        showToast("Couldn't load this campaign", {
          tone: 'error',
          action: { label: 'Retry', onPress: retry },
        });
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [campaignId, isPro, nonce, ready, retry, showToast, timeZone]);

  useFocusEffect(
    useCallback(() => {
      if (!isPro || !ready || !campaignId) return undefined;
      setNonce((value) => value + 1);
      reload();
      return undefined;
    }, [campaignId, isPro, ready, reload]),
  );

  const live = campaign ? isLiveCampaign(campaign) : false;
  const needsResults = campaign ? campaignNeedsResultRefresh(campaign) : false;
  const { win, dismiss } = useUnseenCampaignWin(live && campaign ? [campaign] : []);
  const wonDays = campaign ? campaignDays(campaign).filter((item) => dayIsWon(item.status)) : [];
  const lastWonDay = wonDays.length ? wonDays[wonDays.length - 1] : null;

  useEffect(() => {
    if (!needsResults || !isPro || !ready) return undefined;
    const timer = setInterval(() => {
      setNonce((value) => value + 1);
      reload();
    }, 20000);
    return () => clearInterval(timer);
  }, [isPro, needsResults, ready, reload]);

  if (!isPro) {
    return (
      <Screen title="Campaign" showDemoBanner={false} maxWidth={editorial.columnMax}>
        <EmptyState
          title="Pro campaigns"
          body="Campaign detail is part of the Pro preview."
          action={<Button label="Back" variant="secondary" onPress={() => router.back()} />}
        />
      </Screen>
    );
  }

  if (loading && !campaign) {
    return (
      <Screen title="Campaign" showDemoBanner={false} maxWidth={editorial.columnMax}>
        <View style={styles.toolbar}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Back to campaigns"
            onPress={() => router.back()}
            style={styles.back}>
            <Icon name="chevronBack" color={color.accent.primary} size={layout.iconControl} />
            <Text variant="label" tone="accent">
              Back
            </Text>
          </Pressable>
        </View>
        <CampaignCardSkeleton />
      </Screen>
    );
  }

  if (loadError && !campaign) {
    return (
      <Screen title="Campaign" showDemoBanner={false} maxWidth={editorial.columnMax}>
        <EmptyState
          title="Campaign isn’t loading"
          body="We couldn’t refresh this campaign. Try again in a moment."
          action={<Button label="Try again" onPress={retry} />}
        />
      </Screen>
    );
  }

  if (!campaign) {
    return (
      <Screen title="Campaign" showDemoBanner={false} maxWidth={editorial.columnMax}>
        <EmptyState
          title="Campaign not found"
          body="This campaign is not in your list anymore."
          action={<Button label="Back to campaigns" onPress={() => router.replace('/(tabs)/campaigns')} />}
        />
      </Screen>
    );
  }

  return (
    <Screen
      showDemoBanner={false}
      maxWidth={editorial.columnMax}
      onRefresh={async () => {
        const payload = await fetchCampaigns(undefined, timeZone);
        setCampaign(payload.find((item) => item.id === campaignId) ?? null);
      }}>
      {win ? <CampaignDayWon campaign={win.campaign} day={win.day} onDone={dismiss} /> : null}
      {replaying && lastWonDay && campaign ? (
        <CampaignDayWon campaign={campaign} day={lastWonDay} onDone={() => setReplaying(false)} />
      ) : null}
      <View style={styles.toolbar}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Back to campaigns"
          onPress={() => router.back()}
          style={styles.back}>
          <Icon name="chevronBack" color={color.accent.primary} size={layout.iconControl} />
          <Text variant="label" tone="accent">
            Back
          </Text>
        </Pressable>
        <Text variant="h3" style={styles.title} numberOfLines={1}>
          {campaignTitle(campaign)}
        </Text>
        {live ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Campaign actions"
            onPress={() => {
              setConfirmStop(false);
              setActionsOpen(true);
            }}
            style={styles.more}>
            <Icon name="more" color={color.accent.primary} size={layout.iconNav} />
          </Pressable>
        ) : (
          <View style={styles.moreSpacer} />
        )}
      </View>

      {lastWonDay ? (
        <Button
          label="Replay win celebration"
          variant="secondary"
          onPress={() => setReplaying(true)}
        />
      ) : null}
      <View style={styles.stack}>
        <CampaignDayBoard
          campaign={campaign}
          timeZone={timeZone}
          manageable={live}
          onMore={
            live
              ? () => {
                  setConfirmStop(false);
                  setActionsOpen(true);
                }
              : undefined
          }
          revealDayIndex={win?.day.dayIndex}
        />
        {!live ? (
          <View style={styles.historyActions}>
            {campaign.status === 'stopped' ? (
              <Button
                label="Restore campaign"
                loading={restoring}
                onPress={() => {
                  setRestoring(true);
                  restoreCampaign(campaign.id, timeZone)
                    .then(() => {
                      setRestoring(false);
                      reload();
                      setNonce((value) => value + 1);
                      showToast('Campaign restored', { tone: 'success' });
                    })
                    .catch(() => {
                      setRestoring(false);
                      showToast("Couldn't restore that campaign", { tone: 'error' });
                    });
                }}
              />
            ) : null}
            <Button
              label="Remove campaign"
              variant="destructive"
              loading={removing}
              onPress={() => {
                setRemoving(true);
                deleteCampaign(campaign.id)
                  .then(() => {
                    setRemoving(false);
                    reload();
                    showToast('Campaign removed', { tone: 'success' });
                    router.replace('/(tabs)/campaigns');
                  })
                  .catch(() => {
                    setRemoving(false);
                    showToast("Couldn't remove that campaign", { tone: 'error' });
                  });
              }}
            />
          </View>
        ) : null}
      </View>

      <Sheet
        visible={actionsOpen}
        title="Campaign"
        onClose={() => {
          setActionsOpen(false);
          setConfirmStop(false);
        }}>
        <View style={styles.actions}>
          {confirmStop ? (
            <>
              <Text variant="bodySmall" tone="warning">
                Stop {campaignTitle(campaign)}? Other live campaigns keep running. Past days stay in
                history.
              </Text>
              <Button
                label="Stop campaign"
                variant="destructive"
                loading={busy}
                onPress={() => {
                  setBusy(true);
                  stopCampaign(campaign.id, timeZone)
                    .then(() => {
                      setBusy(false);
                      setActionsOpen(false);
                      setConfirmStop(false);
                      reload();
                      setNonce((value) => value + 1);
                      showToast('Campaign stopped', { tone: 'success' });
                    })
                    .catch(() => {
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
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  toolbar: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[8],
    marginBottom: space[16],
    minHeight: layout.touch,
  },
  back: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: space[4],
    maxWidth: 120,
    minHeight: layout.touch,
  },
  title: {
    flex: 1,
    textAlign: 'center',
  },
  more: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
  moreSpacer: {
    width: layout.touch,
  },
  stack: {
    gap: space[24],
    paddingBottom: space[24],
  },
  historyActions: {
    gap: space[8],
  },
  actions: {
    gap: space[8],
  },
});
