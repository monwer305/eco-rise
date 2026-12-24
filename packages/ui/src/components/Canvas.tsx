// The page canvas: a fixed vertical gradient (flat lime wash today: both stops equal), drawn as a
// full-screen layer behind a screen's scroll view, so it stays put while the content scrolls
// (web and native alike). Decorative: hidden from assistive tech and touches. Text on it is
// checked at both ends (contrastPairs: canvasFrom, canvasTo).
import { useId } from "react";
import { View } from "react-native";
import Svg, { Defs, LinearGradient, Rect, Stop } from "react-native-svg";
import { useTheme } from "../theme";
import { decorative } from "./SoftField";

export function Canvas() {
  const { colors } = useTheme();
  const id = `canvas-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <View {...decorative} testID="canvas" className="absolute inset-0 bg-surface">
      <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
        <Defs>
          <LinearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0" stopColor={colors.canvasFrom} />
            <Stop offset="1" stopColor={colors.canvasTo} />
          </LinearGradient>
        </Defs>
        <Rect width="100" height="100" fill={`url(#${id})`} />
      </Svg>
    </View>
  );
}
