import { useReducedMotion } from '@/src/lib/reducedMotion';
import type { ReactNode } from 'react';
import { useEffect } from 'react';
import {
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Icon } from './Icon';

import { color, layout, motion, overlayShadow, radius, space, zIndex } from '@/src/theme/tokens';

import { Text } from './Text';

type SheetProps = {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** Pinned under the scrolling body, e.g. the primary action. */
  footer?: ReactNode;
};

export function Sheet({ visible, title, onClose, children, footer }: SheetProps) {
  const reduced = useReducedMotion();
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const centered = width >= layout.breakpointMd;

  useEffect(() => {
    if (!visible || Platform.OS !== 'web') return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [visible, onClose]);

  return (
    <Modal
      visible={visible}
      transparent
      animationType={reduced ? "none" : "fade"}
      onRequestClose={onClose}
      accessibilityViewIsModal>
      <View style={styles.root}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Dismiss"
          onPress={onClose}
          style={[styles.backdrop, { zIndex: zIndex.backdrop }]}
        />
        <View
          style={[
            centered ? styles.dialog : styles.sheet,
            centered ? overlayShadow : null,
            {
              maxHeight: height * 0.92,
              paddingBottom: centered ? space[24] : Math.max(insets.bottom, space[16]),
              zIndex: zIndex.dialog,
            },
          ]}>
          <View style={styles.header}>
            <Text variant="h3">{title}</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Close"
              onPress={onClose}
              style={styles.close}>
              <Icon name="close" color={color.text.primary} size={layout.iconControl} />
            </Pressable>
          </View>
          <ScrollView
            style={styles.body}
            keyboardShouldPersistTaps="handled"
            showsVerticalScrollIndicator={false}>
            {children}
          </ScrollView>
          {footer ? <View style={styles.footer}>{footer}</View> : null}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    justifyContent: 'flex-end',
  },
  backdrop: {
    ...StyleSheet.absoluteFill,
    backgroundColor: 'rgba(0,0,0,0.48)',
  },
  sheet: {
    backgroundColor: color.bg.surface,
    borderTopLeftRadius: radius.card,
    borderTopRightRadius: radius.card,
    padding: space[16],
    transitionDuration: `${motion.sheet}ms`,
  },
  dialog: {
    alignSelf: 'center',
    backgroundColor: color.bg.surface,
    borderRadius: radius.card,
    marginBottom: 'auto',
    marginTop: 'auto',
    maxWidth: 480,
    padding: space[24],
    width: '90%',
  },
  header: {
    alignItems: 'center',
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: space[16],
  },
  body: { flexGrow: 0, flexShrink: 1 },
  footer: { gap: space[8], paddingTop: space[12] },
  close: {
    alignItems: 'center',
    height: layout.touch,
    justifyContent: 'center',
    width: layout.touch,
  },
});
