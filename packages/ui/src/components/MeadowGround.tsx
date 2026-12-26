// A low strip of meadow with nothing to count: the foot of the log form and of the moment after it.
// Always the same plants, decorative, never read out. In the moment, yours stands in the middle: a
// sprout, or a seed while the log waits to be sent; `drop` plants it as you watch (SeedDrop).
import { Animated, View } from "react-native";
import Svg, { Path } from "react-native-svg";
import { useReducedMotion } from "../motion";
import { useTheme } from "../theme";
import { meadowGround } from "../tokens";
import { random } from "./Band";
import { SeedMark, SproutMark, TuftMark } from "./Icons";
import { FlowerMark, HILL_FOOT, hillPath, stand, turns, type Spot } from "./MeadowScene";
import { useSceneMotion } from "./sceneMotion";
import { FallingSeed, growing, leaningIn, useSeedDrop } from "./SeedDrop";
import { decorative } from "./SoftField";

const hill = (x: number) => 0.4 - 0.1 * Math.cos(2 * Math.PI * (x - 0.5) * 0.8);
/** The neighbours' places across, clear of the middle: it's yours. */
const ACROSS = { wide: [0.07, 0.17, 0.27, 0.37, 0.64, 0.74, 0.84, 0.93], phone: [0.08, 0.21, 0.34, 0.67, 0.8, 0.92] };
const DEPTHS = [0.18, 0.42, 0.1, 0.34];

function plan(across: number[], grass: number) {
  const next = random(5);
  const spot = (x: number, below: number): Spot => ({ x, y: Math.min(1, hill(x) + below), tilt: 0, far: false });
  return {
    neighbours: across.map((x, index) => ({ ...spot(x, 0.24 + (DEPTHS[index % 4] ?? 0)), size: 26 + next() * 10, tilt: Math.round(next() * 10 - 5) })),
    grass: Array.from({ length: grass }, (_, index) => ({
      ...spot((index + 0.5 + (next() - 0.5) * 0.8) / grass, index % 2 ? 0.02 : 0.2 + next() * 0.35),
      size: 12 + next() * 8,
    })),
    flowers: [0.12, 0.3, 0.71, 0.89].map((x) => spot(x, 0.5)),
  };
}
const plans = { wide: plan(ACROSS.wide, 20), phone: plan(ACROSS.phone, 11) };
const MINE: Spot = { x: 0.5, y: 0.72, tilt: 0, far: false };

export interface MeadowGroundProps {
  wide: boolean;
  /** Yours, in the middle. */
  mine?: "sprout" | "seed";
  /** The other sprouts; off when you're the first. */
  neighbours?: boolean;
  /** Plant yours as you watch, once: decided when it appears. Never with reduce motion. */
  drop?: boolean;
  /** Off while the screen is hidden: whatever moves is at its end. */
  active?: boolean;
  testID?: string;
}

export function MeadowGround({ wide, mine, neighbours = true, drop = false, active = true, testID }: MeadowGroundProps) {
  const { colors } = useTheme();
  const reduced = useReducedMotion();
  const moves = useSceneMotion(active && !reduced, false);
  const clock = useSeedDrop(drop, active && !reduced);
  const { height, mine: tall, flower } = meadowGround;
  const plants = wide ? plans.wide : plans.phone;
  const sway = (key: string, spot: Spot, size: number, ...more: object[]) => ({ transformOrigin: "bottom" as const, transform: [...turns(moves, key, spot, size, height), ...more] });
  return (
    <View
      {...decorative}
      pointerEvents="box-only"
      testID={testID}
      style={{ height }}
      onLayout={(event) => {
        moves.field.resize(event.nativeEvent.layout.width);
      }}
      {...moves.handlers}
    >
      <View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: -HILL_FOOT }}>
        <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
          <Path d={hillPath(hill, height)} fill={colors.meadow} />
        </Svg>
      </View>
      {plants.grass.map((spot, index) => (
        <Animated.View key={`grass-${String(index)}`} style={[stand(spot, spot.size, spot.size, 0.4), sway(`grass-${String(index)}`, spot, spot.size)]}>
          <TuftMark size={spot.size} color={colors.bandAccent} />
        </Animated.View>
      ))}
      {plants.flowers.map((spot, index) => (
        <Animated.View key={`flower-${String(index)}`} style={[stand(spot, flower, flower * 1.4, 1), sway(`flower-${String(index)}`, spot, flower * 1.4)]}>
          <FlowerMark size={flower} sky={index % 2 === 1} />
        </Animated.View>
      ))}
      {(neighbours ? plants.neighbours : []).map((spot, index) => (
        <Animated.View key={`sprout-${String(index)}`} testID="ground-neighbour" style={[stand(spot, spot.size, spot.size, 1), sway(`sprout-${String(index)}`, spot, spot.size, ...(drop ? [leaningIn(clock, spot.x)] : []))]}>
          <SproutMark size={spot.size} leaf={colors.bandAccent} />
        </Animated.View>
      ))}
      {mine ? (
        <Animated.View testID={`ground-mine-${mine}`} style={[stand(MINE, tall, tall, 1), sway("mine", MINE, tall, ...(drop ? [growing(clock)] : []))]}>
          {mine === "seed" ? <SeedMark size={tall} color={colors.bandAccent} /> : <SproutMark size={tall} leaf={colors.bandAccent} />}
        </Animated.View>
      ) : null}
      {drop ? <FallingSeed clock={clock} to={MINE.y * height} /> : null}
    </View>
  );
}
