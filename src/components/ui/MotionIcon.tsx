import { useEffect, useRef, type ComponentProps } from 'react';
import { Animated, type ColorValue } from 'react-native';
import { Icon } from './Icon';
import { useReducedMotion } from '@/src/lib/reducedMotion';
import { motion } from '@/src/theme/tokens';

export function MotionIcon({ active, name, color, size }: { active: boolean; name: ComponentProps<typeof Icon>['name']; color: ColorValue; size: number }) {
  const reduced = useReducedMotion();
  const progress = useRef(new Animated.Value(active ? 1 : 0)).current;
  useEffect(() => {
    const animation = Animated.timing(progress, { toValue: active ? 1 : 0, duration: reduced ? 0 : motion.selection, useNativeDriver: true });
    animation.start();
    return () => animation.stop();
  }, [active, reduced, progress]);
  return <Animated.View style={{ transform: [{ scale: progress.interpolate({ inputRange: [0, 1], outputRange: [1, 1.08] }) }, { translateY: progress.interpolate({ inputRange: [0, 1], outputRange: [0, -2] }) }] }}><Icon name={name} color={color} size={size} /></Animated.View>;
}
