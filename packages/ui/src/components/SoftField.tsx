// The soft colour field behind the big moments (welcome, the moment after logging): a gentle
// sky-to-meadow gradient with one pale glow, drawn as a background only. Text on it is checked
// for AA at both ends of the gradient (test/tokens.test.ts); the glow is the elevated surface,
// which only moves away from the text colour. Never used on buttons, numbers or progress.
import { useId } from "react";
import { View, type ViewProps } from "react-native";
import Svg, { Circle, Defs, LinearGradient, Rect, Stop } from "react-native-svg";
import { useTheme } from "../theme";

export interface SoftFieldProps extends ViewProps {
  className?: string;
}

/** A decorative layer: hidden from assistive tech and from touches. */
export const decorative = {
  accessibilityElementsHidden: true,
  importantForAccessibility: "no-hide-descendants" as const,
  "aria-hidden": true,
  pointerEvents: "none" as const,
};

export function SoftField({ className, children, style, ...props }: SoftFieldProps) {
  const { colors, scheme } = useTheme();
  const id = `field-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <View className={`overflow-hidden ${className ?? ""}`} style={style} {...props}>
      <View {...decorative} className="absolute inset-0">
        <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
          <Defs>
            <LinearGradient id={id} x1="0" y1="0" x2="1" y2="1">
              <Stop offset="0" stopColor={colors.fieldFrom} />
              <Stop offset="1" stopColor={colors.fieldTo} />
            </LinearGradient>
          </Defs>
          <Rect width="100" height="100" fill={`url(#${id})`} />
          <Circle cx="92" cy="6" r="34" fill={colors.surfaceElevated} opacity={scheme === "dark" ? 0.5 : 0.45} />
        </Svg>
      </View>
      {children}
    </View>
  );
}
