import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { color, layout, radius, space, zIndex } from '@/src/theme/tokens';

import { Text } from './Text';

type ToastAction = {
  label: string;
  onPress: () => void;
};

type ToastState = {
  message: string;
  action?: ToastAction;
};

type ToastContextValue = {
  showToast: (message: string, action?: ToastAction) => void;
};

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((message: string, action?: ToastAction) => {
    if (timer.current) clearTimeout(timer.current);
    setToast({ message, action });
    timer.current = setTimeout(() => setToast(null), action ? 6000 : 2800);
  }, []);

  const value = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toast ? (
        <View
          accessibilityLiveRegion="polite"
          accessibilityRole="alert"
          style={[styles.toast, { bottom: insets.bottom + 72, zIndex: zIndex.toast }]}>
          <Text variant="bodySmall" style={styles.message}>
            {toast.message}
          </Text>
          {toast.action ? (
            <Pressable
              accessibilityRole="button"
              onPress={() => {
                toast.action?.onPress();
                setToast(null);
              }}
              style={styles.action}>
              <Text variant="label" tone="accent">
                {toast.action.label}
              </Text>
            </Pressable>
          ) : null}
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
    backgroundColor: color.bg.elevated,
    borderColor: color.border.control,
    borderRadius: radius.button,
    borderWidth: 1,
    flexDirection: 'row',
    gap: space[12],
    left: space[16],
    maxWidth: 480,
    minHeight: layout.touch,
    paddingHorizontal: space[16],
    paddingVertical: space[12],
    position: 'absolute',
    right: space[16],
  },
  message: {
    color: color.text.primary,
    flex: 1,
  },
  action: {
    minHeight: layout.touch,
    justifyContent: 'center',
  },
});
