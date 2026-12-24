// The community goal's bar: one flat fill (`goalFill`) in a well (`goalTrack`), never a
// gradient. Its words say the same thing (colour is never the only signal), and screen readers
// get a progressbar with min, max, now and the words as its value text, on native and web.
import { View } from "react-native";

export interface ProgressBarProps {
  /** How much is done, 0 to 1 (anything else is clamped; not finite counts as 0). */
  value: number;
  /** What the bar is of ("Progress towards A tonne together"). */
  accessibilityLabel: string;
  /** The value in words ("6.4 of 10 t CO₂"). */
  valueText: string;
  testID?: string;
}

/** `value` as a whole percentage, 0 to 100. */
export function progressPercent(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  return Math.min(100, Math.floor(value * 100));
}

export function ProgressBar({ value, accessibilityLabel, valueText, testID }: ProgressBarProps) {
  const percent = progressPercent(value);
  // A start that isn't 0 still shows as a sliver of fill.
  const width = percent === 0 && Number.isFinite(value) && value > 0 ? 2 : percent;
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
      <View testID={testID ? `${testID}-fill` : undefined} className="h-full rounded-full bg-goal-fill" style={{ width: `${String(width)}%` }} />
    </View>
  );
}
