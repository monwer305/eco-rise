// Together's meadow: three hills with one sprout per so many people, among grass and flowers. The
// sprouts are the only count. Grass and flowers are the same whatever the numbers say, so they never
// look like a score or a reward. A sprout keeps the place its index gives it: when more people join,
// new ones grow between the others and nothing moves. Circles keep the plainer `Meadow`.
import { useLayoutEffect, useRef, useState } from "react";
import { Animated, Easing, View } from "react-native";
import Svg, { Circle, Ellipse, Path } from "react-native-svg";
import { useReducedMotionSetting } from "../motion";
import { useTheme } from "../theme";
import { meadowScene, motion } from "../tokens";
import { MEADOW_MAX, random } from "./Band";
import { SeedMark, SproutMark, TuftMark } from "./Icons";
import { fieldUnit } from "./Illustrations";
import { leanStyle, useSceneMotion, type SceneMotion } from "./sceneMotion";
import { decorative } from "./SoftField";
import { Text } from "./Text";

/** Each hill's top edge, as a share of the scene's height, at `x` (0 to 1 across). */
const hills = {
  far: (x: number) => 0.27 - 0.21 * Math.cos(2 * Math.PI * (x - 0.8)),
  mid: (x: number) => 0.4 - 0.11 * Math.cos(2 * Math.PI * (x - 0.26)),
  near: (x: number) => 0.56 - 0.07 * Math.cos(2 * Math.PI * (x - 0.62) * 0.9),
};

/** The hills run on this far under the caption, so no edge shows where they meet. */
export const HILL_FOOT = 14;

/** Drawn in a box HILL_FOOT taller than the scene, so scaled back: plants stand on the edge that's drawn. */
export function hillPath(top: (x: number) => number, height: number) {
  const scale = (100 * height) / (height + HILL_FOOT);
  return `M0 100${Array.from({ length: 41 }, (_, step) => `L${String(step * 2.5)} ${(top(step / 40) * scale).toFixed(2)}`).join("")}L100 100Z`;
}
const hillPaths = (height: number) => ({ far: hillPath(hills.far, height), mid: hillPath(hills.mid, height), near: hillPath(hills.near, height) });
const paths = { wide: hillPaths(meadowScene.wide.height), phone: hillPaths(meadowScene.phone.height) };

export interface Spot {
  /** Across, and down to the plant's base: 0 to 1 of the scene. */
  x: number;
  y: number;
  /** Degrees. */
  tilt: number;
  /** On the middle hill, farther away. */
  far: boolean;
}

/** Steps across and in depth that spread any number of sprouts evenly (the golden ratio and the square root of 2). */
const GOLDEN = 0.6180339887;
const ROOT_TWO = 0.4142135624;

/** Where sprout `index` grows, from its index alone: three in ten on the middle hill. `depth` 0 (far) to 1 (near) sets its size. */
export function sceneSpot(index: number): Spot & { depth: number } {
  const next = random(0x3a1 + index * 7919);
  const place = index % 10;
  const back = Math.floor(index / 10) * 3 + Math.floor(place / 3);
  const tilt = Math.round((next() * 2 - 1) * 6);
  if (place % 3 === 2) {
    const x = 0.05 + 0.9 * ((0.18 + back * GOLDEN) % 1);
    return { x, y: hills.mid(x) + 0.07 + next() * 0.05, tilt, far: true, depth: 0 };
  }
  const front = index - Math.floor(index / 10) * 3 - Math.floor((place + 1) / 3);
  const x = 0.03 + 0.94 * ((0.1 + front * GOLDEN) % 1);
  const depth = (0.75 + front * ROOT_TWO) % 1;
  const top = hills.near(x) + 0.1;
  return { x, y: top + depth * (0.98 - top), tilt, far: false, depth };
}

/** The grass and flowers: always the same, whatever the count. */
function decorate(grass: number, flowers: number) {
  const next = random(77);
  return {
    grass: Array.from({ length: grass }, (_, index) => {
      const x = (index + 0.5 + (next() - 0.5) * 0.9) / grass;
      const far = index % 3 === 0;
      const top = far ? hills.mid(x) : hills.near(x);
      const y = Math.min(0.99, index % 2 ? top + 0.02 : top + 0.06 + next() * (0.94 - top));
      return { x, y, far, size: 11 + next() * 10, tilt: Math.round((next() * 2 - 1) * 8) };
    }),
    flowers: Array.from({ length: flowers }, (_, index) => {
      const x = 0.04 + (0.92 * (index + 0.5 + (next() - 0.5) * 0.6)) / flowers;
      const top = hills.near(x);
      return { x, y: top + 0.13 + next() * (0.8 - top), far: false, size: 16 + next() * 5, tilt: Math.round((next() * 2 - 1) * 7), sky: index % 2 === 1 };
    }),
  };
}
const decoration = { wide: decorate(meadowScene.wide.grass, meadowScene.wide.flowers), phone: decorate(meadowScene.phone.grass, meadowScene.phone.flowers) };

export function FlowerMark({ size, sky }: { size: number; sky: boolean }) {
  const { colors } = useTheme();
  return (
    <Svg width={size} height={size * 1.4} viewBox="0 0 20 28">
      <Path
        d="M10 27.5C10 21 10.4 17 10 10M10 21c-2.6 0-4.4-1.2-5-3.4 2.8-.2 4.6 1 5 3.4Z"
        stroke={colors.bandAccent}
        strokeWidth={1.5}
        fill={colors.bandAccent}
        strokeLinecap="round"
        opacity={0.75}
      />
      {[0, 72, 144, 216, 288].map((turn) => (
        <Ellipse key={turn} cx="10" cy="4.6" rx="2.7" ry="3.7" fill={sky ? colors.flowerSky : colors.flowerSun} transform={`rotate(${String(turn)} 10 8.6)`} />
      ))}
      <Circle cx="10" cy="8.6" r="2.3" fill={sky ? colors.flowerSun : colors.meadow} />
    </Svg>
  );
}

/** Where a plant `width` by `height` px stands: its base on the spot, nearer ones in front. */
export const stand = (spot: Spot, width: number, height: number, opacity: number) => ({
  position: "absolute" as const,
  left: `${String(spot.x * 100)}%` as const,
  top: `${String(spot.y * 100)}%` as const,
  marginLeft: -width / 2,
  marginTop: -height,
  zIndex: Math.round(spot.y * 100),
  opacity,
});

/** A plant's turns, all around its base: its own tilt, away from a pointer, in the breeze. */
export const turns = (moves: SceneMotion, key: string, spot: Spot, height: number, sceneHeight: number) => [
  { rotate: `${String(spot.tilt)}deg` },
  leanStyle(moves.field.plant(key, spot.x, spot.y * sceneHeight - height / 2)),
  moves.swayStyle(spot.x),
];

interface Layer {
  moves: SceneMotion;
  height: number;
  /** The plants on the middle hill, or the ones in front of it. */
  far: boolean;
}

/** The sprouts grow in from the left, in this many steps. */
export const COLUMNS = 8;

/**
 * The sprouts growing in, a value per column; again when `picture` (what they count) changes. Not
 * `known` yet whether motion is welcome: still in the ground, rather than growing and then jumping.
 */
export function useGrowth(picture: string | null, known: boolean, moving: boolean): Animated.Value[] {
  const [columns] = useState(() => Array.from({ length: COLUMNS }, () => new Animated.Value(0)));
  const grown = useRef<string | null>(null);
  // Before the frame is drawn: a new picture never shows full-grown and then starts over.
  useLayoutEffect(() => {
    if (picture === null || grown.current === picture) return undefined;
    const still = known && !moving;
    for (const column of columns) column.setValue(still ? 1 : 0);
    if (still) grown.current = picture;
    if (still || !known) return undefined;
    // From here nothing is full-grown: if this is cut short, whichever picture comes next starts over.
    grown.current = null;
    const easing = Easing.bezier(...motion.easeOut);
    const run = Animated.stagger(
      motion.duration.growSpread / (COLUMNS - 1),
      columns.map((column) => Animated.timing(column, { toValue: 1, duration: motion.duration.grow, easing, useNativeDriver: true })),
    );
    run.start(({ finished }) => {
      if (finished) grown.current = picture;
    });
    return () => {
      run.stop();
    };
  }, [columns, picture, known, moving]);
  return columns;
}

function Sprouts({ whole, rest, near, columns, moves, height, far }: Layer & { whole: number; rest: boolean; near: number; columns: Animated.Value[] }) {
  const { colors } = useTheme();
  return Array.from({ length: whole + (rest ? 1 : 0) }, (_, index) => {
    const spot = sceneSpot(index);
    if (spot.far !== far) return null;
    const seed = index === whole;
    const size = seed ? 20 : Math.round(meadowScene.far + (near - meadowScene.far) * spot.depth);
    const scale = columns[Math.min(COLUMNS - 1, Math.floor(spot.x * COLUMNS))] ?? 1;
    return (
      <Animated.View
        key={index}
        testID={seed ? "scene-seed" : "scene-sprout"}
        style={[
          stand(spot, size, size, far ? meadowScene.opacity.farSprout : 1),
          { transformOrigin: "bottom", transform: [...turns(moves, `sprout-${String(index)}`, spot, size, height), { scale }] },
        ]}
      >
        {seed ? <SeedMark size={size} color={colors.bandAccent} /> : <SproutMark size={size} leaf={colors.bandAccent} />}
      </Animated.View>
    );
  });
}

function Greenery({ plants, moves, height, far }: Layer & { plants: ReturnType<typeof decorate> }) {
  const { colors } = useTheme();
  return (
    <>
      {plants.grass.map((spot, index) => {
        if (spot.far !== far) return null;
        const key = `grass-${String(index)}`;
        const place = stand(spot, spot.size, spot.size, far ? meadowScene.opacity.farGrass : meadowScene.opacity.grass);
        return (
          <Animated.View key={key} testID={far ? "scene-grass-mid" : "scene-grass-near"} style={[place, { transformOrigin: "bottom", transform: turns(moves, key, spot, spot.size, height) }]}>
            <TuftMark size={spot.size} color={colors.bandAccent} />
          </Animated.View>
        );
      })}
      {(far ? [] : plants.flowers).map((spot, index) => {
        const key = `flower-${String(index)}`;
        const tall = spot.size * 1.4;
        return (
          <Animated.View key={key} style={[stand(spot, spot.size, tall, 1), { transformOrigin: "bottom", transform: turns(moves, key, spot, tall, height) }]}>
            <FlowerMark size={spot.size} sky={spot.sky} />
          </Animated.View>
        );
      })}
    </>
  );
}

export interface MeadowSceneProps {
  /** How many people; null or 0: the scene without sprouts or caption, not read out. */
  people: number | null;
  /** The count is on its way: room for the caption, so nothing jumps. */
  loading?: boolean;
  /** Room for the caption with nobody to count too, so nothing under the band moves. */
  captionRoom?: boolean;
  /** "481 people". */
  peopleLabel: string;
  /** "took part today"; the sprouts grow in again when it changes. */
  phrase: string;
  wide: boolean;
  /** Off while the screen is hidden: whatever moves is at its end. */
  active?: boolean;
  /** How far the page is scrolled, in px: the hills behind sink a little with it. */
  scrollY?: Animated.Value;
  /** Formats the people per sprout like the count above it ("50M"). */
  formatCount?: (value: number) => string;
  testID?: string;
}

const grouped = (value: number) => new Intl.NumberFormat("en").format(value);

/** For a Band's `foot`: it reaches up a little behind the band's content. */
export function MeadowScene({ people, loading = false, captionRoom = false, peopleLabel, phrase, wide, active = true, scrollY, formatCount = grouped, testID }: MeadowSceneProps) {
  const { colors } = useTheme();
  // Asked for here, before there is a count: the answer takes a moment.
  const reduced = useReducedMotionSetting();
  const measures = wide ? meadowScene.wide : meadowScene.phone;
  const plants = wide ? decoration.wide : decoration.phone;
  const count = people !== null && Number.isFinite(people) && people > 0 ? Math.floor(people) : 0;
  const unit = fieldUnit(count, MEADOW_MAX);
  const whole = Math.min(Math.floor(count / unit), MEADOW_MAX);
  const moving = active && reduced === false;
  const moves = useSceneMotion(moving, !loading);
  const columns = useGrowth(count > 0 ? phrase : null, reduced !== null, moving);
  const { over } = meadowScene.scroll;
  const sink = (share: number) =>
    scrollY && !reduced ? { transform: [{ translateY: scrollY.interpolate({ inputRange: [0, over], outputRange: [0, over * share], extrapolate: "clamp" }) }] } : undefined;
  const sinks = { far: sink(meadowScene.scroll.far), mid: sink(meadowScene.scroll.mid), near: undefined };
  const layer = { moves, height: measures.height };
  const sprouts = { ...layer, whole, rest: count > whole * unit, near: measures.near, columns };
  const each = (format: (value: number) => string) => (unit === 1 ? "Each sprout is one person" : `Each sprout is ${format(unit)} people`);
  return (
    <View
      testID={testID}
      {...(count === 0 ? { ...decorative, pointerEvents: "box-none" as const } : { accessible: true, accessibilityRole: "image" as const, accessibilityLabel: `${peopleLabel} ${phrase}, shown as a meadow. ${each(grouped)}.` })}
      className="w-full"
      style={{ marginTop: -measures.overlap }}
    >
      {/* The box hears pointers and touches; the plants in it don't. */}
      <View
        {...decorative}
        pointerEvents="box-only"
        testID="scene-box"
        style={{ height: measures.height }}
        onLayout={(event) => {
          moves.field.resize(event.nativeEvent.layout.width);
        }}
        {...moves.handlers}
      >
        {(["far", "mid", "near"] as const).map((hill) => (
          <Animated.View key={hill} style={[{ position: "absolute", top: 0, left: 0, right: 0, bottom: -HILL_FOOT }, sinks[hill]]}>
            <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
              <Path testID={`scene-hill-${hill}`} d={(wide ? paths.wide : paths.phone)[hill]} fill={{ far: colors.meadowFar, mid: colors.meadowMid, near: colors.meadow }[hill]} />
            </Svg>
          </Animated.View>
        ))}
        {/* What stands on the middle hill sinks with it. */}
        {[true, false].map((far) => (
          <Animated.View key={String(far)} style={[{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0 }, far ? sinks.mid : undefined]}>
            <Greenery {...layer} far={far} plants={plants} />
            {count > 0 ? <Sprouts {...sprouts} far={far} /> : null}
          </Animated.View>
        ))}
      </View>
      {count > 0 || loading || captionRoom ? (
        <View {...decorative} className="items-center bg-meadow px-4 pb-3">
          <Text variant="caption" tone="onBand" numeric className="text-center font-semibold">
            {count > 0 ? each(formatCount) : "\u00A0"}
          </Text>
        </View>
      ) : null}
    </View>
  );
}
