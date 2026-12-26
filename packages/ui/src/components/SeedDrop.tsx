// A log that was counted (or saved to send later): the button's place turns into a seed, it falls
// on the hill, and yours grows there while the others lean in. One clock runs it all, so it's right
// wherever it stops: at 1 everything is planted. Only the picture waits for it, never the words.
import { useEffect, useState } from "react";
import { Animated, Easing, View } from "react-native";
import { useTheme } from "../theme";
import { motion, sizes, spacing } from "../tokens";
import { decorative } from "./SoftField";

const { duration, fade, land, gone, grow, lean, above, size } = motion.seedDrop;
const STEPS = 10;
const linear = (share: number) => share;

/** `clock` as a value that goes from `from` to `to` between two moments (ms), along `ease`. The native driver takes no easing here, so it's drawn in steps. */
export function during(clock: Animated.Value, [start, end]: readonly [number, number], [from, to]: readonly [number, number], ease = linear) {
  const steps = Array.from({ length: STEPS + 1 }, (_, step) => step / STEPS);
  return clock.interpolate({
    inputRange: steps.map((share) => (start + (end - start) * share) / duration),
    outputRange: steps.map((share) => from + (to - from) * ease(share)),
    extrapolate: "clamp",
  });
}

/** Runs once if `drop` was asked for when it appeared; at its end as soon as `moving` is off. */
export function useSeedDrop(drop: boolean, moving: boolean): Animated.Value {
  const [clock] = useState(() => new Animated.Value(drop ? 0 : 1));
  useEffect(() => {
    if (!drop) return undefined;
    if (!moving) {
      clock.setValue(1);
      return undefined;
    }
    const run = Animated.timing(clock, { toValue: 1, duration, easing: linear, useNativeDriver: true });
    run.start();
    return () => {
      run.stop();
    };
  }, [clock, drop, moving]);
  return clock;
}

/** Yours, growing where the seed fell. */
export const growing = (clock: Animated.Value) => ({ scale: during(clock, [grow, duration], [0, 1], Easing.bezier(...motion.easeOut)) });

/** A neighbour at `x` (0 to 1) leans towards the middle, most when it's near, and stands up again. */
export function leaningIn(clock: Animated.Value, x: number) {
  const degrees = (x < 0.5 ? 1 : -1) * (lean - Math.abs(x - 0.5) * 12);
  return { rotate: clock.interpolate({ inputRange: [0, 0.4, 0.68, 1], outputRange: ["0deg", "0deg", `${degrees.toFixed(1)}deg`, "0deg"] }) };
}

/** The button that fades and the seed that falls from its middle to `to` (px from the ground's top). */
export function FallingSeed({ clock, to }: { clock: Animated.Value; to: number }) {
  const { colors } = useTheme();
  const seen = Animated.multiply(during(clock, [0, fade], [0, 1]), during(clock, [land, gone], [1, 0]));
  const fall = during(clock, [fade, land], [0, to + above - size / 2], (share) => share * share);
  return (
    <View {...decorative} pointerEvents="none" style={{ position: "absolute", top: -above, left: 0, right: 0, height: 0, zIndex: 100 }}>
      <Animated.View
        testID="ground-button"
        style={{ position: "absolute", left: spacing[5], right: spacing[5], top: -sizes.touch / 2, height: sizes.touch, borderRadius: sizes.touch, backgroundColor: colors.primary, opacity: during(clock, [0, fade], [1, 0]) }}
      />
      <Animated.View
        testID="ground-falling"
        style={{ position: "absolute", left: "50%", top: -size / 2, width: size, height: size, marginLeft: -size / 2, borderRadius: size, backgroundColor: colors.bandAccent, opacity: seen, transform: [{ translateY: fall }] }}
      />
    </View>
  );
}
