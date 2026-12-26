// What everyone's logs add up to in one metric, as a tile of its colour: its name, a big quiet icon,
// the number and its unit. Not a control: with a mouse over it it rises a little and its icon moves,
// and nothing depends on that.
import type { ReactNode } from "react";
import { Animated, View } from "react-native";
import { useFeedback } from "../feedback";
import { useTheme } from "../theme";
import { impactTile, motion, radius, spacing, type ColorTokens } from "../tokens";
import { Icon, type IconName } from "./Icons";
import { Tally } from "./Tally";
import { Text } from "./Text";

export type ImpactKind = "co2" | "water" | "waste" | "trees";

const LOOKS: Record<ImpactKind, { fill: keyof ColorTokens; icon: IconName; light: keyof ColorTokens; moves: "across" | "down" | "grows" }> = {
  co2: { fill: "impactCo2", icon: "air", light: "sun", moves: "across" },
  water: { fill: "impactWater", icon: "water", light: "sky", moves: "down" },
  waste: { fill: "impactWaste", icon: "waste", light: "leaf", moves: "grows" },
  trees: { fill: "impactTrees", icon: "nature", light: "accent", moves: "grows" },
};

export interface ImpactTileProps {
  kind: ImpactKind;
  /** "CO₂". */
  name: string;
  value: number;
  format: (value: number) => string;
  /** "kg of CO₂ saved". */
  unit: string;
  /** The number and its unit for screen readers. */
  accessibilityLabel: string;
  /** On the hero band, where it's a little lower. */
  inBand?: boolean;
  testID?: string;
}

/** Fills the width it's given (`ImpactTiles`). */
export function ImpactTile({ kind, name, value, format, unit, accessibilityLabel, inBand = false, testID }: ImpactTileProps) {
  const { colors, scheme } = useTheme();
  const { hovered, hoverProps, style, iconMoves } = useFeedback({ lift: motion.hover.tile });
  const { fill, icon, light, moves } = LOOKS[kind];
  const { icon: size, top, glow } = impactTile;
  return (
    <View testID={testID} style={{ flexGrow: 1 }} {...hoverProps}>
      <Animated.View
        style={[
          { flexGrow: 1, minHeight: inBand ? impactTile.inBand : impactTile.minHeight, padding: spacing[4], justifyContent: "space-between", borderRadius: radius.lg, backgroundColor: colors[fill] },
          hovered ? { boxShadow: `0px 10px 26px ${colors[fill]}${glow}` } : null,
          style,
        ]}
      >
        <Animated.View style={[{ position: "absolute", top: spacing[3], right: spacing[3], opacity: impactTile.opacity[scheme] }, iconMoves[moves]]}>
          <Icon name={icon} size={size} color={scheme === "dark" ? colors.onImpact : colors[light]} />
        </Animated.View>
        {/* The name beside the icon, the number always below it. */}
        <View style={{ minHeight: top, paddingRight: size }}>
          <Text variant="label" tone="onImpact">
            {name}
          </Text>
        </View>
        <View>
          <Tally size="title" tone="onImpact" value={value} format={format} accessibilityLabel={accessibilityLabel} />
          {/* The number's label says it too. */}
          <Text variant="label" tone="onImpact" aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            {unit}
          </Text>
        </View>
      </Animated.View>
    </View>
  );
}

/**
 * The tiles, two in a row with an odd last one across, or all in one `row` (one on its own stays
 * a tile, not a banner).
 */
export function ImpactTiles({ children, row = false, testID }: { children: ReactNode[]; row?: boolean; testID?: string }) {
  return (
    <View testID={testID} style={{ flexDirection: "row", flexWrap: row ? "nowrap" : "wrap", gap: spacing[3] }}>
      {children.map((tile, index) => (
        <View key={index} style={row ? { flex: 1, maxWidth: children.length === 1 ? impactTile.alone : undefined } : { flexGrow: 1, flexBasis: "40%" }}>
          {tile}
        </View>
      ))}
    </View>
  );
}
