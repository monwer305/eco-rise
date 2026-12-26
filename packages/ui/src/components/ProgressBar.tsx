// The community goal's bar: one flat fill (`goalFill`) in a well (`goalTrack`), never a
// gradient. Its words say the same thing (colour is never the only signal), and screen readers
// get a progressbar with min, max, now and the words as its value text, on native and web.
import { useEffect, useState } from "react";
import { Animated, Easing, useWindowDimensions, View } from "react-native";
import { useReducedMotionSetting } from "../motion";
import { motion } from "../tokens";

export interface ProgressBarProps {
  /** How much is done, 0 to 1 (anything else is clamped; not finite counts as 0). */
  value: number;
  /** What the bar is of ("Progress towards A tonne together"). */
  accessibilityLabel: string;
  /** The value in words ("6.4 of 10 t CO₂"). */
  valueText: string;
  /** Slide in to the value, once, when it appears (at the value with reduce motion). */
  arrives?: boolean;
  /** Off while the screen is hidden: at its value. */
  active?: boolean;
  testID?: string;
}

/** The fill at its full width, coming in from the left: only a transform moves, and its round end stays round. */
function ArrivingFill({ width, active, testID }: { width: number; active: boolean; testID?: string }) {
  const reduced = useReducedMotionSetting();
  const [arrived] = useState(() => new Animated.Value(0));
  // Until it's measured: farther than any bar is wide.
  const [well, setWell] = useState(useWindowDimensions().width);
  useEffect(() => {
    if (reduced === null) return undefined;
    if (reduced || !active) {
      arrived.setValue(1);
      return undefined;
    }
    const run = Animated.timing(arrived, { toValue: 1, duration: motion.duration.bar, easing: Easing.bezier(...motion.easeOut), useNativeDriver: true });
    run.start();
    return () => {
      run.stop();
    };
  }, [arrived, reduced, active]);
  return (
    <View
      className="h-full"
      onLayout={(event) => {
        setWell(event.nativeEvent.layout.width);
      }}
    >
      <Animated.View testID={testID} style={{ height: "100%", width: `${String(width)}%`, transform: [{ translateX: arrived.interpolate({ inputRange: [0, 1], outputRange: [(-well * width) / 100, 0] }) }] }}>
        <View className="h-full rounded-full bg-goal-fill" />
      </Animated.View>
    </View>
  );
}

/** `value` as a whole percentage, 0 to 100. */
export function progressPercent(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  return Math.min(100, Math.floor(value * 100));
}

export function ProgressBar({ value, accessibilityLabel, valueText, arrives = false, active = true, testID }: ProgressBarProps) {
  const percent = progressPercent(value);
  // A start that isn't 0 still shows as a sliver of fill.
  const width = percent === 0 && Number.isFinite(value) && value > 0 ? 2 : percent;
  const fillID = testID ? `${testID}-fill` : undefined;
  return (
    <View
      testID={testID}
      accessible
      role="progressbar"
      aria-label={accessibilityLabel}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      aria-valuetext={valueText}
      className="h-3 overflow-hidden rounded-full bg-goal-track"
    >
      {arrives ? (
        <ArrivingFill width={width} active={active} testID={fillID} />
      ) : (
        <View testID={fillID} className="h-full rounded-full bg-goal-fill" style={{ width: `${String(width)}%` }} />
      )}
    </View>
  );
}
