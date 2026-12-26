// A low strip of meadow with nothing to count: the foot of the log form, of the moment after it and
// of your profile on Me. Always the same plants, decorative, never read out. In the moment, yours stands in the middle: a
// sprout, or a seed while the log waits to be sent; `drop` plants it as you watch (SeedDrop).
import { Animated, View } from "react-native";
import Svg, { Path } from "react-native-svg";
import { useReducedMotionSetting } from "../motion";
import { useTheme } from "../theme";
import { meadowGround } from "../tokens";
import { random } from "./Band";
import { SeedMark, SproutMark, TuftMark } from "./Icons";
import { COLUMNS, FlowerMark, HILL_FOOT, hillPath, stand, turns, useGrowth, type Spot } from "./MeadowScene";
import { useSceneMotion } from "./sceneMotion";
import { FallingSeed, growing, leaningIn, useSeedDrop } from "./SeedDrop";
import { decorative } from "./SoftField";

const hill = (x: number) => 0.4 - 0.1 * Math.cos(2 * Math.PI * (x - 0.5) * 0.8);
/** The neighbours' places across, clear of the middle: it's yours. */
const ACROSS = { wide: [0.07, 0.17, 0.27, 0.37, 0.64, 0.74, 0.84, 0.93], phone: [0.08, 0.21, 0.34, 0.67, 0.8, 0.92] };
const DEPTHS = [0.18, 0.42, 0.1, 0.34];

const spot = (x: number, below: number): Spot => ({ x, y: Math.min(1, hill(x) + below), tilt: 0, far: false });

function plan(across: number[], grass: number) {
  const next = random(5);
  return {
    height: meadowGround.height,
    neighbours: across.map((x, index) => ({ ...spot(x, 0.24 + (DEPTHS[index % 4] ?? 0)), size: 26 + next() * 10, tilt: Math.round(next() * 10 - 5) })),
    grass: Array.from({ length: grass }, (_, index) => ({
      ...spot((index + 0.5 + (next() - 0.5) * 0.8) / grass, index % 2 ? 0.02 : 0.2 + next() * 0.35),
      size: 12 + next() * 8,
    })),
    flowers: [0.12, 0.3, 0.71, 0.89].map((x) => ({ ...spot(x, 0.5), size: meadowGround.flower })),
  };
}

/** The one on Me: plants all the way across, at every depth. */
function planMe({ height, sprouts, grass, flowers }: { height: number; sprouts: number; grass: number; flowers: number }) {
  const next = random(9);
  const [small, tall] = meadowGround.me.sizes;
  const tilt = (most: number) => Math.round((next() * 2 - 1) * most);
  const across = (index: number, of: number, spread: number) => 0.03 + (0.94 * (index + 0.5 + (next() - 0.5) * spread)) / of;
  return {
    height,
    neighbours: Array.from({ length: sprouts }, (_, index) => {
      const x = across(index, sprouts, 0.55);
      const depth = [0.42, 0.92, 0.18, 0.68][index % 4] ?? 0;
      const below = 0.1 + depth * (0.88 - hill(x));
      return { ...spot(x, below), size: Math.round(small + (tall - small) * depth), tilt: tilt(6) };
    }),
    grass: Array.from({ length: grass }, (_, index) => {
      const x = across(index, grass, 0.9);
      return { ...spot(x, index % 2 ? 0.02 : 0.06 + next() * (0.94 - hill(x))), size: 11 + next() * 10, tilt: tilt(8) };
    }),
    flowers: Array.from({ length: flowers }, (_, index) => {
      const x = across(index, flowers, 0.6);
      return { ...spot(x, 0.13 + next() * (0.8 - hill(x))), size: 13 + next() * 4, tilt: tilt(7) };
    }),
  };
}
const plans = { wide: plan(ACROSS.wide, 20), phone: plan(ACROSS.phone, 11), meWide: planMe(meadowGround.me.wide), mePhone: planMe(meadowGround.me.phone) };
const MINE: Spot = { x: 0.5, y: 0.72, tilt: 0, far: false };

export interface MeadowGroundProps {
  wide: boolean;
  /** Under your profile: lower, with its own plants, and the sprouts grow in when it appears. */
  me?: boolean;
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

export function MeadowGround({ wide, me = false, mine, neighbours = true, drop = false, active = true, testID }: MeadowGroundProps) {
  const { colors } = useTheme();
  const reduced = useReducedMotionSetting();
  const moving = active && reduced !== true;
  const moves = useSceneMotion(moving, me && reduced !== null);
  const clock = useSeedDrop(drop, moving);
  const columns = useGrowth(me ? "me" : null, reduced !== null, moving);
  const tall = meadowGround.mine;
  const plants = me ? (wide ? plans.meWide : plans.mePhone) : wide ? plans.wide : plans.phone;
  const { height } = plants;
  /** What a neighbour does beyond leaning from a pointer: grow in on Me, lean in to a seed that falls. */
  const joins = (x: number) => [...(drop ? [leaningIn(clock, x)] : []), ...(me ? [{ scale: columns[Math.min(COLUMNS - 1, Math.floor(x * COLUMNS))] ?? 1 }] : [])];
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
        <Animated.View key={`flower-${String(index)}`} style={[stand(spot, spot.size, spot.size * 1.4, 1), sway(`flower-${String(index)}`, spot, spot.size * 1.4)]}>
          <FlowerMark size={spot.size} sky={index % 2 === 1} />
        </Animated.View>
      ))}
      {(neighbours ? plants.neighbours : []).map((spot, index) => (
        <Animated.View key={`sprout-${String(index)}`} testID="ground-neighbour" style={[stand(spot, spot.size, spot.size, 1), sway(`sprout-${String(index)}`, spot, spot.size, ...joins(spot.x))]}>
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
