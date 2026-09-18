import { useMemo, useRef, useState } from 'react';
import {
  Animated,
  PanResponder,
  StyleSheet,
  View,
  type LayoutChangeEvent,
  type ViewStyle,
} from 'react-native';

import { Icon } from '@/src/components/ui/Icon';
import { Text } from '@/src/components/ui/Text';
import { color, layout, radius, space } from '@/src/theme/tokens';
import { useReducedMotion } from '@/src/lib/reducedMotion';

// Past this fraction of the row the release commits; below it the row settles back.
const COMMIT_FRACTION = 0.4;
// A flick removes even when short, so a fast small drag still reads as intent.
const COMMIT_VELOCITY = 0.5;
// Horizontal travel before the gesture is claimed, so vertical scrolling still wins.
const CLAIM_SLOP = 12;

type SwipeToRemoveProps = {
  children: React.ReactNode;
  onRemove: () => void;
  /** Announced by assistive technology, which cannot perform the swipe. */
  accessibilityLabel: string;
  label?: string;
  busy?: boolean;
  style?: ViewStyle;
};

/**
 * Swipe a row to the left to remove it.
 *
 * Built on PanResponder rather than a gesture library: the project has no gesture
 * handler dependency and this needs to keep working in the web export. Screen readers
 * cannot swipe, so the row also carries an accessibility action.
 */
export function SwipeToRemove({
  children,
  onRemove,
  accessibilityLabel,
  label = 'Remove',
  busy = false,
  style,
}: SwipeToRemoveProps) {
  const reduced = useReducedMotion();
  const translateX = useRef(new Animated.Value(0)).current;
  const [width, setWidth] = useState(0);
  const [sliding, setSliding] = useState(false);

  const responder = useMemo(
    () =>
      PanResponder.create({
        onMoveShouldSetPanResponder: (_event, gesture) =>
          !busy &&
          gesture.dx < -CLAIM_SLOP &&
          Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
        onPanResponderGrant: () => setSliding(true),
        onPanResponderMove: (_event, gesture) => {
          // Leftward only; a rightward drag has nothing to reveal.
          translateX.setValue(Math.min(0, gesture.dx));
        },
        onPanResponderRelease: (_event, gesture) => {
          const threshold = Math.max(72, (width || 320) * COMMIT_FRACTION);
          const committed =
            -gesture.dx > threshold || gesture.vx < -COMMIT_VELOCITY;
          if (!committed) {
            setSliding(false);
            Animated.spring(translateX, {
              toValue: 0,
              useNativeDriver: false,
              bounciness: 0,
            }).start();
            return;
          }
          Animated.timing(translateX, {
            toValue: -(width || 320),
            duration: reduced ? 0 : 160,
            useNativeDriver: false,
          }).start(() => {
            setSliding(false);
            onRemove();
          });
        },
        onPanResponderTerminate: () => {
          setSliding(false);
          Animated.spring(translateX, {
            toValue: 0,
            useNativeDriver: false,
            bounciness: 0,
          }).start();
        },
      }),
    [busy, onRemove, reduced, translateX, width],
  );

  const onLayout = (event: LayoutChangeEvent) =>
    setWidth(event.nativeEvent.layout.width);

  return (
    <View
      style={[styles.wrap, style]}
      onLayout={onLayout}
      accessibilityActions={[{ name: 'remove', label }]}
      onAccessibilityAction={(event) => {
        if (event.nativeEvent.actionName === 'remove') onRemove();
      }}
      accessibilityHint={`Swipe left to ${label.toLowerCase()}`}
      accessibilityLabel={accessibilityLabel}>
      {sliding || busy ? (
        <View style={styles.backdrop} pointerEvents="none">
          <Icon name="trash" color={color.bg.surface} size={layout.iconControl} />
          <Text variant="label" style={styles.backdropLabel}>
            {busy ? 'Removing' : label}
          </Text>
        </View>
      ) : null}
      <Animated.View
        {...responder.panHandlers}
        style={[styles.row, { transform: [{ translateX }] }]}>
        {children}
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    borderRadius: radius.card,
    overflow: 'hidden',
    position: 'relative',
  },
  backdrop: {
    alignItems: 'center',
    backgroundColor: color.status.danger,
    borderRadius: radius.card,
    bottom: 0,
    flexDirection: 'row',
    gap: space[8],
    justifyContent: 'flex-end',
    left: 0,
    paddingHorizontal: space[20],
    position: 'absolute',
    right: 0,
    top: 0,
  },
  backdropLabel: {
    color: color.bg.surface,
  },
  row: {
    backgroundColor: color.bg.surface,
  },
});
