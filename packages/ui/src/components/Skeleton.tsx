// A placeholder block in the shape of what's loading. Pulses gently unless the system asks for
// less motion; hidden from screen readers (the loading region announces itself instead).
import { useEffect, useState } from "react";
import { Animated, View, type DimensionValue } from "react-native";
import { useReducedMotion } from "../motion";
import { motion } from "../tokens";

export interface SkeletonProps {
  width?: DimensionValue;
  /** One of the type scale's line heights, or a block height in px from the spacing scale. */
  height: number;
  rounded?: "sm" | "md" | "lg" | "full";
  className?: string;
}

const roundedClass = { sm: "rounded-sm", md: "rounded-md", lg: "rounded-lg", full: "rounded-full" } as const;

export function Skeleton({ width = "100%", height, rounded = "sm", className }: SkeletonProps) {
  const reduced = useReducedMotion();
  const [opacity] = useState(() => new Animated.Value(1));
  useEffect(() => {
    if (reduced) {
      opacity.setValue(1);
      return undefined;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 0.55, duration: motion.duration.slow * 2, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 1, duration: motion.duration.slow * 2, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => {
      loop.stop();
    };
  }, [opacity, reduced]);
  return (
    <Animated.View style={{ opacity, width, height }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <View className={`flex-1 bg-surface-sunken ${roundedClass[rounded]} ${className ?? ""}`} />
    </Animated.View>
  );
}

/** A region that is loading: announced once as busy, with the skeletons inside it. */
export function LoadingRegion({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={label}
      aria-busy
      accessibilityLiveRegion="polite"
      className="gap-3"
    >
      {children}
    </View>
  );
}
