import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { fetchSportyBetCode, isAbortError } from '@/src/api/client';
import { Button } from '@/src/components/ui/Button';
import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { useToast } from '@/src/components/ui/Toast';
import { shouldFetchSportyBetCode } from '@/src/lib/campaign';
import { copyText } from '@/src/lib/clipboard';
import { color, layout, radius, space } from '@/src/theme/tokens';
import type { BookingCode } from '@/src/types/football';

type SportyBetCodeProps = {
  booking?: BookingCode | null;
  labels: string[];
  campaignId?: string;
  dayIndex?: number | null;
};

export function SportyBetCode({ booking, labels, campaignId, dayIndex }: SportyBetCodeProps) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [current, setCurrent] = useState<BookingCode | null>(booking ?? null);
  const [fetching, setFetching] = useState(false);
    const missing = shouldFetchSportyBetCode(booking);

  useEffect(() => {
    setCurrent(booking ?? null);
  }, [campaignId, dayIndex]);

  useEffect(() => {
    if (booking?.status === 'ready' && booking.code) {
      setCurrent(booking);
    }
  }, [booking]);

  useEffect(() => {
    if (!campaignId || dayIndex == null || !labels.length || !booking || !missing) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let started = false;
    const pull = () => {
      setFetching(true);
      const refresh = !started;
      started = true;
      fetchSportyBetCode(campaignId, dayIndex, controller.signal, refresh)
        .then((next) => {
          if (controller.signal.aborted) return;
          setCurrent(next);
          if (next.status === 'pending') {
            timer = setTimeout(pull, 2000);
            return;
          }
          setFetching(false);
        })
        .catch((error: unknown) => {
          if (isAbortError(error) || controller.signal.aborted) return;
          setFetching(false);
        });
    };
    pull();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [campaignId, dayIndex, labels.length, missing]);

  const shown =
    fetching && shouldFetchSportyBetCode(current)
      ? {
          book: current?.book ?? booking?.book ?? 'SportyBet',
          country: current?.country ?? booking?.country ?? 'ng',
          status: 'pending',
          note: 'SportyBet code is being prepared from these selections.',
        }
      : current ?? booking;
  if (!shown || !labels.length) return null;
  const slip = labels.join('\n');
  const ready = shown.status === 'ready' && Boolean(shown.code);
  const value = ready ? shown.code! : slip;

  const onCopy = async () => {
    setBusy(true);
    try {
      const result = await copyText(value);
      showToast(
        ready
          ? result === 'copied'
            ? 'SportyBet code copied'
            : 'SportyBet code ready to share'
          : result === 'copied'
            ? 'Selections copied'
            : 'Selections ready to share',
        { tone: 'success' },
      );
    } catch {
      showToast(ready ? "Couldn't copy the SportyBet code" : "Couldn't copy selections", {
        tone: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={styles.card}>
      <View style={styles.header}>
        <Icon name="copy" color={color.accent.primary} size={layout.iconNav} />
        <View style={styles.copy}>
          <Text variant="label">SportyBet code</Text>
          {ready ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Copy SportyBet code ${shown.code}`}
              onPress={onCopy}
              style={({ pressed }) => [styles.codeHit, pressed && styles.pressed]}>
              <Text variant="h2" style={styles.code}>
                {shown.code}
              </Text>
            </Pressable>
          ) : (
            <Text variant="bodySmall" tone="secondary">
              {shown.status === 'pending'
                ? 'Preparing a booking code from these selections.'
                : 'A selection could not be matched on SportyBet.'}
            </Text>
          )}
        </View>
      </View>
      <Button
        label={ready ? 'Copy code' : 'Copy selections'}
        variant="secondary"
        compact
        loading={busy}
        onPress={onCopy}
      />
      <Text variant="caption" tone="muted">
        {shown.note}
      </Text>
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
  header: {
    alignItems: 'flex-start',
    flexDirection: 'row',
    gap: space[12],
  },
  copy: {
    flex: 1,
    gap: space[4],
    minWidth: 0,
  },
  codeHit: {
    minHeight: layout.touch,
    justifyContent: 'center',
  },
  code: {
    fontVariant: ['tabular-nums'],
    letterSpacing: 1,
  },
  pressed: {
    backgroundColor: color.bg.hover,
  },
});
