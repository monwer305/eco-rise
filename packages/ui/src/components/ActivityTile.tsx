// An activity as a tile that opens it: a picture on its category's tint, a hill behind the title, and
// the category under it. The whole tile is one button. Under a pointer or the keyboard it rises a
// little and its picture moves; nothing depends on that. A long title is never cut: the tile grows.
import type { ComponentRef, ReactNode, Ref } from "react";
import { Animated, Pressable, useWindowDimensions, View } from "react-native";
import Svg, { Ellipse } from "react-native-svg";
import { blend } from "../contrast";
import { useFeedback, type IconMove } from "../feedback";
import { useTheme } from "../theme";
import { activityTile, motion, radius, sizes, spacing, tintRoles } from "../tokens";
import { useFocusRing } from "./FocusRing";
import { activityLook, Icon, type IconName } from "./Icons";
import { decorative } from "./SoftField";
import { Text } from "./Text";

/** How each picture moves: what rides goes across, what falls goes down, what turns or tips does. */
const MOVES: Partial<Record<IconName, IconMove>> = {
  transport: "across",
  bus: "across",
  water: "down",
  shower: "down",
  compost: "down",
  energy: "turns",
  washer: "turns",
  food: "tips",
  bottle: "tips",
  shirt: "tips",
};

/** A tile's measures and how many fit side by side in this window (one on tiny phones and with large text). */
export function useActivityTileSize(small = false) {
  const { width, fontScale } = useWindowDimensions();
  const window = width >= sizes.wide ? "wide" : "phone";
  const { below, fontScale: largest } = activityTile.single;
  const columns = width < below || fontScale > largest ? 1 : window === "phone" ? 2 : small ? 4 : 3;
  return { ...activityTile[small ? "small" : "normal"][window], gap: activityTile.gap[window], columns };
}

export interface ActivityTileProps {
  title: string;
  /** As the catalogue has it ("home_energy"): picks the tint, and the picture if the title doesn't. */
  category: string;
  /** In words ("Home energy"). */
  categoryName: string;
  onPress: () => void;
  /** For the favourites: lower, without the category's name (screen readers still hear it). */
  small?: boolean;
  accessibilityHint?: string;
  testID?: string;
  ref?: Ref<ComponentRef<typeof View>>;
}

/** Fills the cell it's given (`ActivityTiles`). */
export function ActivityTile({ title, category, categoryName, onPress, small = false, accessibilityHint, testID, ref }: ActivityTileProps) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const feedback = useFeedback({ lift: motion.hover.tile, focused: ring.focused });
  const size = useActivityTileSize(small);
  const { icon, tint } = activityLook(title, category);
  const [ink, soft] = [colors[tintRoles[tint].icon], colors[tintRoles[tint].background]];
  const lit = feedback.hovered || ring.focused;
  const { opacity, glow } = activityTile;
  return (
    <View {...feedback.hoverProps} style={{ flexGrow: 1 }}>
      <Animated.View style={[{ flexGrow: 1, borderRadius: radius.lg }, lit ? { boxShadow: `0px 10px 26px ${ink}${glow}` } : null, feedback.style]}>
        <Pressable
          ref={ref}
          testID={testID}
          accessibilityRole="button"
          accessibilityLabel={`${title}. ${categoryName}`}
          accessibilityHint={accessibilityHint}
          onFocus={ring.onFocus}
          onBlur={ring.onBlur}
          onPress={onPress}
          {...feedback.pressProps}
          // The ring below shows the focus, not the browser's own line.
          className="web:outline-none"
          style={{
            flexGrow: 1,
            minHeight: size.minHeight,
            paddingBottom: size.padding,
            overflow: "hidden",
            borderRadius: radius.lg,
            borderWidth: 1,
            borderColor: lit ? ink : blend(ink, soft, opacity.edge),
            backgroundColor: soft,
          }}
        >
          <View {...decorative} style={{ position: "absolute", top: size.middle - size.disc / 2, alignSelf: "center", width: size.disc, height: size.disc, borderRadius: radius.full, backgroundColor: ink, opacity: opacity.disc }} />
          <View style={{ flexGrow: 1, justifyContent: "flex-end", paddingTop: size.room, paddingHorizontal: size.padding }}>
            {/* Tied to the title's end, so the category is always below it: muted text on the hill is too faint. */}
            <View {...decorative} style={{ position: "absolute", left: 0, right: 0, bottom: size.above, height: size.hill, opacity: opacity.hill }}>
              <Svg width="100%" height={size.hill} viewBox={`0 0 100 ${String(size.hill)}`} preserveAspectRatio="none">
                <Ellipse cx={50} cy={size.hill / 2} rx={60} ry={size.hill / 2} fill={ink} />
              </Svg>
            </View>
            <Text variant="subheading">{title}</Text>
          </View>
          {small ? null : (
            <View style={{ paddingHorizontal: size.padding }}>
              <Text variant="caption">{categoryName}</Text>
            </View>
          )}
          <Animated.View {...decorative} style={[{ position: "absolute", top: size.middle - size.icon / 2, alignSelf: "center" }, feedback.iconMoves[MOVES[icon] ?? "grows"]]}>
            <Icon name={icon} size={size.icon} color={ink} stroke={1.5} />
          </Animated.View>
        </Pressable>
        <View {...decorative} className={ring.overlayClass} style={{ borderRadius: radius.lg + spacing[1] }} />
      </Animated.View>
    </View>
  );
}

/** Tiles side by side, as many as fit, those in a row equally tall. A last row that isn't full keeps its tiles' width. */
export function ActivityTiles({ children, small = false }: { children: ReactNode[]; small?: boolean }) {
  const { columns, gap } = useActivityTileSize(small);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", rowGap: gap, marginHorizontal: -gap / 2 }}>
      {children.map((tile, index) => (
        <View key={index} style={{ width: `${String(100 / columns)}%`, paddingHorizontal: gap / 2 }}>
          {tile}
        </View>
      ))}
    </View>
  );
}
