import { useEffect, useState } from 'react';

import { Text, type AppTextProps } from '@/src/components/ui/Text';
import { useReducedMotion } from '@/src/lib/reducedMotion';

type CountUpProps = AppTextProps & {
  to: number;
  duration?: number;
  delay?: number;
  decimals?: number;
  playKey?: number | string;
};

/** Counts from 1.00 up to the value; jumps straight to it under reduced motion. */
export function CountUp({ to, duration = 1100, delay = 0, decimals = 2, playKey = 0, ...rest }: CountUpProps) {
  const reduced = useReducedMotion();
  const [value, setValue] = useState(reduced ? to : 1);

  useEffect(() => {
    if (reduced) {
      setValue(to);
      return undefined;
    }
    let frame = 0;
    let startedAt = 0;
    const timer = setTimeout(() => {
      const tick = (now: number) => {
        startedAt = startedAt || now;
        const t = Math.min(1, (now - startedAt) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        setValue(1 + (to - 1) * eased);
        if (t < 1) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }, delay);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
    };
  }, [to, duration, delay, reduced, playKey]);

  return <Text {...rest}>{value.toFixed(decimals)}</Text>;
}
