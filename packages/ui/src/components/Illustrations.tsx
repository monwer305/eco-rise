// Calm, bundled illustrations, drawn here: a morning scene with a sprout (welcome, empty states
// and the moment after logging) and the shared field (one sprout per fixed number of people,
// a picture that only grows: there is no "remaining" part and no target). Decorative except
// the field, which says in words what it shows.
import { useEffect, useState } from "react";
import { Animated, Easing, View } from "react-native";
import Svg, { Circle, Ellipse, Path } from "react-native-svg";
import { useReducedMotion } from "../motion";
import { useTheme } from "../theme";
import { motion } from "../tokens";
import { SeedMark, SproutMark } from "./Icons";
import { decorative } from "./SoftField";
import { Text } from "./Text";

export interface SproutSceneProps {
  /** Height in px; the scene keeps its proportions and centres in the width it has. */
  height?: number;
  /** Grow and settle the sprout once when it appears (off with reduce motion). */
  settle?: boolean;
  testID?: string;
}

/** Hills, a pale sun, a few small sprouts and one in front: you, among others. */
export function SproutScene({ height = 140, settle = false, testID }: SproutSceneProps) {
  const { colors } = useTheme();
  const reduced = useReducedMotion();
  const animate = settle && !reduced;
  const [growth] = useState(() => new Animated.Value(animate ? 0 : 1));
  useEffect(() => {
    if (!animate) {
      growth.setValue(1);
      return undefined;
    }
    const run = Animated.timing(growth, {
      toValue: 1,
      duration: motion.duration.settle,
      // Ease-out cubic: quick to start, slow to settle, no overshoot.
      easing: Easing.bezier(0.33, 1, 0.68, 1),
      useNativeDriver: true,
    });
    run.start();
    return () => {
      run.stop();
    };
  }, [animate, growth]);
  const width = height * (320 / 140);
  const sprout = height * 0.5;
  return (
    <View testID={testID} {...decorative} style={{ height }} className="w-full items-center justify-end overflow-hidden">
      <View style={{ width, height }}>
        <Svg width={width} height={height} viewBox="0 0 320 140">
          <Circle cx="248" cy="44" r="26" fill={colors.sunSoft} />
          <Circle cx="248" cy="44" r="36" fill={colors.sunSoft} opacity={0.5} />
          <Ellipse cx="80" cy="150" rx="150" ry="50" fill={colors.leafSoft} />
          <Ellipse cx="250" cy="156" rx="140" ry="52" fill={colors.accentSoft} />
          {[
            [52, 104, 0.8],
            [96, 98, 1],
            [214, 106, 0.85],
            [268, 112, 0.75],
          ].map(([x = 0, y = 0, s = 1]) => (
            <Path
              key={`${String(x)}-${String(y)}`}
              transform={`translate(${String(x)} ${String(y)}) scale(${String(s)})`}
              d="M0 0v-12M0-8c0-5-3.5-8-9-8 0 5 3.5 8 9 8ZM0-10c0-4.5 3-7.5 8-7.5 0 4.6-3.1 7.5-8 7.5Z"
              fill={colors.leaf}
              stroke={colors.leaf}
              strokeWidth={1.5}
              strokeLinejoin="round"
              opacity={0.7}
            />
          ))}
        </Svg>
        <Animated.View
          style={{
            position: "absolute",
            left: width / 2 - sprout / 2,
            bottom: height * 0.12,
            width: sprout,
            height: sprout,
            opacity: growth,
            transformOrigin: "bottom",
            transform: [
              { scale: growth.interpolate({ inputRange: [0, 1], outputRange: [0.55, 1] }) },
              { translateY: growth.interpolate({ inputRange: [0, 1], outputRange: [sprout * 0.15, 0] }) },
            ],
          }}
        >
          <SproutMark size={sprout} leaf={colors.primary} stem={colors.accent} />
        </Animated.View>
      </View>
    </View>
  );
}

const UNIT_STEPS = [1, 2, 5] as const;

/** The smallest "nice" number of people per sprout (1, 2, 5, 10, 20, 50…) that fits `max` sprouts. */
export function fieldUnit(people: number, max = 60): number {
  for (let scale = 1; ; scale *= 10) {
    for (const step of UNIT_STEPS) {
      const unit = step * scale;
      if (Math.floor(people / unit) <= max) return unit;
    }
  }
}

export interface PeopleFieldProps {
  people: number;
  /** "people did something good today" style phrase for screen readers, after the number. */
  description: string;
  /** The formatted count, e.g. "1,204 people". */
  peopleLabel: string;
  testID?: string;
}

/**
 * The shared field: one sprout per `unit` people, and a seed for the rest. Labelled with what
 * each sprout stands for; screen readers hear the real number, not the marks.
 */
export function PeopleField({ people, description, peopleLabel, testID }: PeopleFieldProps) {
  const { colors } = useTheme();
  const unit = fieldUnit(people);
  const whole = Math.floor(people / unit);
  const rest = people - whole * unit;
  const legend = unit === 1 ? "Each sprout is one person." : `Each sprout is ${String(unit)} people${rest > 0 ? "; the seed is the rest of you" : ""}.`;
  return (
    <View testID={testID} className="gap-2">
      <View accessible accessibilityRole="image" accessibilityLabel={`${peopleLabel} ${description}, shown as a field of sprouts. ${legend}`} className="flex-row flex-wrap gap-1">
        {Array.from({ length: whole }, (_, index) => (
          <SproutMark key={index} size={22} leaf={colors.accent} />
        ))}
        {rest > 0 ? <SeedMark size={22} color={colors.accent} /> : null}
      </View>
      <Text variant="caption" tone="muted" accessibilityElementsHidden importantForAccessibility="no-hide-descendants" aria-hidden>
        {legend}
      </Text>
    </View>
  );
}
