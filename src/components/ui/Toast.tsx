import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { color, editorial, layout, overlayShadow, radius, space, zIndex } from '@/src/theme/tokens';

import { Icon } from './Icon';
import { Text } from './Text';

export type ToastTone = 'neutral' | 'success' | 'error';

export type ToastAction = {
  label: string;
  onPress: () => void;
};

export type ToastOptions = {
  action?: ToastAction;
  tone?: ToastTone;
  durationMs?: number;
};

type ToastState = {
  message: string;
  action?: ToastAction;
  tone: ToastTone;
};

type ToastContextValue = {
  showToast: (message: string, options?: ToastOptions) => void;
  hideToast: () => void;
};

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const hideToast = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setToast(null);
  }, []);

  const showToast = useCallback(
    (message: string, options?: ToastOptions) => {
      if (timer.current) clearTimeout(timer.current);
      const tone = options?.tone ?? 'neutral';
      setToast({ message, action: options?.action, tone });
      const duration =
        options?.durationMs ??
        (options?.action ? 8000 : tone === 'error' ? 5000 : 2800);
      timer.current = setTimeout(() => setToast(null), duration);
    },
    [],
  );

  const value = useMemo(() => ({ showToast, hideToast }), [hideToast, showToast]);
  const iconName = toast?.tone === 'success' ? 'success' : toast?.tone === 'error' ? 'alert' : null;
  const iconColor =
    toast?.tone === 'success'
      ? color.accent.primary
      : toast?.tone === 'error'
        ? color.status.danger
        : color.text.secondary;

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toast ? (
        <View
          accessibilityLiveRegion={toast.tone === 'error' ? 'assertive' : 'polite'}
          accessibilityRole="alert"
          pointerEvents="box-none"
          style={[
            styles.toast,
            overlayShadow,
            toast.tone === 'error' && styles.error,
            toast.tone === 'success' && styles.success,
            { bottom: insets.bottom + editorial.navHeight, zIndex: zIndex.toast },
          ]}>
          {iconName ? <Icon name={iconName} color={iconColor} size={layout.iconControl} /> : null}
          <Text variant="bodySmall" style={styles.message}>
            {toast.message}
          </Text>
          {toast.action ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={toast.action.label}
              onPress={() => {
                const action = toast.action;
                hideToast();
                action?.onPress();
              }}
              style={styles.action}>
              <Text variant="label" tone="accent">
                {toast.action.label}
              </Text>
            </Pressable>
          ) : null}
          <Pressable accessibilityRole="button" accessibilityLabel="Dismiss" onPress={hideToast} style={styles.dismiss}>
            <Icon name="close" color={color.text.secondary} size={layout.iconControl} />
          </Pressable>
        </View>
      ) : null}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider');
  return ctx;
}

const styles = StyleSheet.create({
  toast: {
    alignItems: 'center',
    alignSelf: 'center',
    backgroundColor: color.bg.surface,
    borderColor: color.border.subtle,
    borderRadius: radius.button,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[8],
    left: space[16],
    maxWidth: 480,
    minHeight: layout.touch,
    paddingHorizontal: space[12],
    paddingVertical: space[8],
    position: 'absolute',
    right: space[16],
  },
  error: {
    borderColor: color.status.danger,
  },
  success: {
    borderColor: color.accent.primary,
  },
  message: {
    color: color.text.primary,
    flex: 1,
  },
  action: {
    justifyContent: 'center',
    minHeight: layout.touch,
    paddingHorizontal: space[4],
  },
  dismiss: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
