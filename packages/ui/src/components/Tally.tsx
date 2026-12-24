// The big shared number. Counts up gently to its new value (from where it was), or jumps
// straight there when the system asks for less motion. Screen readers hear the final value,
// once, politely; the in-between numbers are hidden from them.
import { useEffect, useRef, useState } from "react";
import { Platform, useWindowDimensions, View } from "react-native";
import { useReducedMotion } from "../motion";
import { motion, sizes } from "../tokens";
import { Text, type TextTone } from "./Text";

export interface TallyProps {
  value: number;
  /** Turns a number into what's shown, e.g. `1,204` or `3.4 t CO₂`. */
  format: (value: number) => string;
  /** What screen readers say; defaults to the formatted value. */
  accessibilityLabel?: string;
  /** `hero`: the band's big number (60 px wide, 52 px on phones). */
  size?: "hero" | "display" | "title" | "heading";
  /** Default: the deep green; `bandAccent` on the hero band. */
  tone?: TextTone;
  /** The count-up's length in ms (default: the tally token). */
  duration?: number;
  testID?: string;
}

function easeOutCubic(t: number): number {
  return 1 - (1 - t) ** 3;
}

/** The value shown while counting up to `to` (from the last value shown); exact at the end. */
export function useCountUp(to: number, reduced: boolean, duration: number = motion.duration.tally): number {
  const still = reduced || duration <= 0;
  const [shown, setShown] = useState(0);
  const fromRef = useRef(0);
  useEffect(() => {
    if (still) {
      fromRef.current = to;
      return undefined;
    }
    const from = fromRef.current;
    const start = Date.now();
    let frame = 0;
    const step = () => {
      const t = from === to ? 1 : Math.min(1, (Date.now() - start) / duration);
      const next = t >= 1 ? to : from + (to - from) * easeOutCubic(t);
      fromRef.current = next;
      setShown(next);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [to, still, duration]);
  return still ? to : shown;
}

export function Tally({ value, format, accessibilityLabel, size = "display", tone = "accent", duration, testID }: TallyProps) {
  const reduced = useReducedMotion();
  const shown = useCountUp(value, reduced, duration);
  const label = accessibilityLabel ?? format(value);
  const wide = useWindowDimensions().width >= sizes.wide;
  const hero = size === "hero";
  const variant = hero ? (wide ? "hero" : "heroPhone") : size;
  // Native: a hero number shrinks to fit its line rather than wrap (web keeps px sizes as set).
  const fit = hero && Platform.OS !== "web" ? { numberOfLines: 1, adjustsFontSizeToFit: true } : {};
  return (
    // On web a labelled element needs a role: "img" (a picture of a number) is the one that
    // lets the label stand in for the animated digits.
    <View
      testID={testID}
      accessible
      role={Platform.OS === "web" ? "img" : undefined}
      accessibilityRole={Platform.OS === "web" ? undefined : "text"}
      accessibilityLabel={label}
      accessibilityLiveRegion="polite"
    >
      <Text
        variant={variant}
        tone={tone}
        numeric
        {...fit}
        accessibilityRole="none"
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
        aria-hidden
      >
        {format(shown)}
      </Text>
    </View>
  );
}
