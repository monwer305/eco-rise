// The hero band at the top of Together and Me: one green, a gentle top-left to bottom-right
// gradient (a single hue, behind text only: never on a number fill, never a "reward" sweep).
// Text on it uses `onBand` (checked at both ends of the gradient), the big number `bandAccent`.
// On phones it reaches the screen's edges and top and rounds off at the bottom; on wide screens
// it's a card. The meadow sits along its foot; the moon or sun may stand in its top-right corner.
import { useEffect, useId, useState, type ReactNode } from "react";
import { Animated, Easing, useWindowDimensions, View, type LayoutChangeEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Defs, LinearGradient, Path, Rect, Stop } from "react-native-svg";
import { useReducedMotion } from "../motion";
import { useTheme } from "../theme";
import { meadowScene, sizes } from "../tokens";
import { SeedMark, SproutMark, TuftMark } from "./Icons";
import { fieldUnit } from "./Illustrations";
import { decorative } from "./SoftField";
import { Text } from "./Text";

export interface BandProps {
  children: ReactNode;
  /** Drawn along the bottom edge, edge to edge (the meadow). */
  foot?: ReactNode;
  /** `strip`: a smaller band across the top of a card (no bleeding, no rounding of its own). */
  variant?: "hero" | "strip";
  /** The moon or sun in the top-right corner (`BandSky` puts it beside a number instead). */
  sky?: boolean;
  testID?: string;
}

/**
 * The moon (dark) or the sun (light) in the band's top-right corner, or `beside` a hero number: at the
 * right edge of the box that number starts. Decorative, still, behind the content. Left out where
 * words could reach it (narrow phones, large text): the sun is pale.
 */
export function BandSky({ top = 0, beside = false, testID }: { top?: number; beside?: boolean; testID?: string }) {
  const { scheme, colors } = useTheme();
  const { width, fontScale } = useWindowDimensions();
  const wide = width >= sizes.wide;
  if (fontScale > (wide ? 1.3 : 1) || width < meadowScene.skyFrom) return null;
  const { size, top: from, right } = (wide ? meadowScene.wide : meadowScene.phone).sky;
  const disc = (r: number, opacity: number) => <Circle cx="40" cy="40" r={r} fill={scheme === "dark" ? colors.onBand : colors.sunSoft} fillOpacity={opacity} />;
  return (
    <View {...decorative} testID={testID} style={{ position: "absolute", top: beside ? meadowScene.skyBeside : top + from, right: beside ? 0 : right, width: size, height: size }}>
      <Svg width="100%" height="100%" viewBox="0 0 80 80">
        {scheme === "dark" ? (
          <>
            {disc(38, 0.06)}
            {disc(25, 0.3)}
            <Circle cx="32" cy="34" r="5" fill={colors.band} fillOpacity={0.18} />
            <Circle cx="47" cy="45" r="7" fill={colors.band} fillOpacity={0.14} />
            <Circle cx="46" cy="28" r="3" fill={colors.band} fillOpacity={0.16} />
          </>
        ) : (
          <>
            {disc(38, 0.13)}
            {disc(31, 0.16)}
            {disc(23, 0.85)}
          </>
        )}
      </Svg>
    </View>
  );
}

export function Band({ children, foot, variant = "hero", sky = false, testID }: BandProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const wide = useWindowDimensions().width >= sizes.wide;
  const id = `band-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  // Phones: undo the screen's padding (px-5, py-6) so the band reaches the edges and the top.
  const strip = variant === "strip";
  const shape = strip ? "" : wide ? "rounded-xl" : "-mx-5 -mt-6 rounded-b-xl";
  // The band is as tall as its content. Before the meadow: 24 px wide, 16 px on phones.
  const phoneBottom = foot ? "pb-4" : "pb-6";
  const padding = strip ? "px-6 py-4" : wide ? "px-8 pb-6 pt-8" : `px-5 pt-6 ${phoneBottom}`;
  return (
    <View testID={testID} className={`overflow-hidden ${shape}`} style={wide || strip ? undefined : { paddingTop: insets.top }}>
      <View {...decorative} className="absolute inset-0">
        <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
          <Defs>
            <LinearGradient id={id} x1="0" y1="0" x2="1" y2="1">
              <Stop offset="0" stopColor={colors.band} />
              <Stop offset="1" stopColor={colors.bandTo} />
            </LinearGradient>
          </Defs>
          <Rect width="100" height="100" fill={`url(#${id})`} />
        </Svg>
      </View>
      {sky ? <BandSky top={wide || strip ? 0 : insets.top} testID={testID ? `${testID}-sky` : undefined} /> : null}
      {/* Above the foot: a scene may reach up behind the words, and still hears a pointer between them. */}
      <View pointerEvents="box-none" className={`gap-4 ${padding}`} style={{ zIndex: 1 }}>{children}</View>
      {foot}
    </View>
  );
}

/** Most sprouts the meadow shows: the unit grows (1, 2, 5, 10, 20, 50…) to stay under it. */
export const MEADOW_MAX = 40;

/** A small deterministic random number generator (mulberry32): the same seed, the same meadow. */
export function random(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * The hill's top edge, as a share of the meadow's height, at `x` (0 to 1 across): it follows
 * the drawn curve (M0 30 C 20 0, 80 0, 100 30), whose crest is near the top, so there's no
 * empty band of sky above the hill.
 */
function hillTop(x: number): number {
  return 0.075 + 0.225 * (2 * x - 1) ** 2;
}

export interface SproutSpot {
  /** Across, 0 to 1. */
  x: number;
  /** Down to the sprout's base, 0 to 1 of the meadow's height. */
  y: number;
  size: number;
  /** Degrees. */
  tilt: number;
}

/**
 * Where sprout `index` grows: from its index alone (a golden-ratio sequence across, a seeded
 * depth, size 18–28 px and tilt ±6°), so a new sprout never moves the ones already there.
 */
export function sproutSpot(index: number): SproutSpot {
  const next = random(0xec0 + index * 7919);
  const x = 0.05 + 0.9 * ((0.5 + index * 0.6180339887) % 1);
  const top = hillTop(x);
  const y = top + 0.12 + next() * (0.94 - top - 0.12);
  return { x, y, size: Math.round(18 + next() * 10), tilt: Math.round((next() * 2 - 1) * 6) };
}

/** With `tufts`, a meadow with fewer sprouts than this has grass where the next ones will grow. */
export const MEADOW_FULL = 7;

export interface TuftSpot {
  key: string;
  /** The sprout spot it stands at, with its distance from it in px. */
  spot: SproutSpot;
  dx: number;
  dy: number;
  size: number;
}

/** Two tufts for each sprout missing from the first MEADOW_FULL, by its spot: a sprout only ever replaces its own. */
export function tuftSpots(sprouts: number): TuftSpot[] {
  return Array.from({ length: Math.max(0, MEADOW_FULL - sprouts) }, (_, missing) => {
    const index = sprouts + missing;
    const spot = sproutSpot(index);
    const next = random(0x7f1 + index * 6151);
    return [-1, 1].map((side) => ({
      key: `${String(index)}${side < 0 ? "a" : "b"}`,
      spot,
      dx: side * (7 + next() * 3),
      dy: Math.round(next() * 5) - 2,
      size: Math.round(10 + next() * 4),
    }));
  }).flat();
}

const PEOPLE = { one: "person", many: "people" };

export interface MeadowProps {
  /** How many people, or whatever `noun` counts. Null: no count to show, a bare picture (no legend, not read out). */
  people: number | null;
  /** What a sprout stands for, when it isn't people. */
  noun?: { one: string; many: string };
  /** How many one sprout stands for, when something else than the count decides it (a goal): it then never changes. */
  unit?: number;
  /** Grass where the next sprouts will grow, while there are few (tuftSpots). Decoration: never explained. */
  tufts?: boolean;
  /** "481 people". */
  peopleLabel: string;
  /** "so far", "today"… */
  phrase: string;
  /** The hill's height in px (the one-line caption adds 28): 112 on phones, 160 wide. */
  height: number;
  /** Formats the people per sprout like the count above it ("50M"); default: grouped digits. */
  formatCount?: (value: number) => string;
  testID?: string;
}

/**
 * The collective picture: a hill with one sprout per `unit` and a small seed for the
 * rest. It only grows, has no empty or "to go" part, and is read as one sentence.
 */
const grouped = (value: number) => new Intl.NumberFormat("en").format(value);

export function Meadow({ people, noun = PEOPLE, unit: fixedUnit, tufts = false, peopleLabel, phrase, height, formatCount = grouped, testID }: MeadowProps) {
  const { colors } = useTheme();
  const reduced = useReducedMotion();
  const [width, setWidth] = useState(0);
  // A count that isn't a positive finite number draws an empty hill (never an endless one).
  const count = people !== null && Number.isFinite(people) && people > 0 ? Math.floor(people) : 0;
  const unit = fixedUnit ?? fieldUnit(count, MEADOW_MAX);
  const whole = Math.min(Math.floor(count / unit), MEADOW_MAX);
  // With a fixed unit, a full meadow stays full: nothing is added past MEADOW_MAX.
  const rest = fixedUnit !== undefined && whole >= MEADOW_MAX ? 0 : count - whole * unit;
  const each = unit === 1 ? `Each sprout is one ${noun.one}` : `Each sprout is ${formatCount(unit)} ${noun.many}`;
  // Read out in full digits: "50M" can be read as "50 metres".
  const spoken = unit === 1 ? each : `Each sprout is ${grouped(unit)} ${noun.many}`;
  const spots = Array.from({ length: whole + (rest > 0 ? 1 : 0) }, (_, index) => ({ index, ...sproutSpot(index), seed: index === whole }));
  // Farther up the hill first, so nearer sprouts are drawn over them.
  const drawn = [...spots].sort((a, b) => a.y - b.y);
  const newest = whole - 1;
  const [growth] = useState(() => new Animated.Value(reduced ? 1 : 0));
  useEffect(() => {
    if (reduced) {
      growth.setValue(1);
      return undefined;
    }
    const run = Animated.timing(growth, { toValue: 1, duration: 400, easing: Easing.bezier(0.33, 1, 0.68, 1), useNativeDriver: true });
    run.start();
    return () => {
      run.stop();
    };
  }, [growth, reduced]);
  return (
    <View
      testID={testID}
      {...(people === null
        ? decorative
        : { accessible: true, accessibilityRole: "image" as const, accessibilityLabel: `${peopleLabel} ${phrase}, shown as a meadow. ${spoken}.` })}
      className="w-full"
    >
      <View
        {...decorative}
        style={{ height }}
        onLayout={(event: LayoutChangeEvent) => {
          setWidth(event.nativeEvent.layout.width);
        }}
      >
        <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
          <Path d="M0 30 C 20 0, 80 0, 100 30 L 100 100 L 0 100 Z" fill={colors.meadow} />
        </Svg>
        {width > 0 && tufts
          ? tuftSpots(whole).map(({ key, spot, dx, dy, size }) => (
              <View key={key} testID="meadow-tuft" className="absolute opacity-40" style={{ left: spot.x * width + dx - size / 2, top: spot.y * height + dy - size }}>
                <TuftMark size={size} color={colors.bandAccent} />
              </View>
            ))
          : null}
        {width > 0
          ? drawn.map((spot) => {
              const style = {
                position: "absolute" as const,
                left: spot.x * width - spot.size / 2,
                top: spot.y * height - spot.size,
                width: spot.size,
                height: spot.size,
                transformOrigin: "bottom" as const,
              };
              const mark = spot.seed ? (
                <SeedMark size={spot.size * 0.7} color={colors.bandAccent} />
              ) : (
                <SproutMark size={spot.size} leaf={colors.bandAccent} />
              );
              if (spot.index === newest) {
                return (
                  <Animated.View key={spot.index} style={[style, { transform: [{ rotate: `${String(spot.tilt)}deg` }, { scale: growth }] }]}>
                    {mark}
                  </Animated.View>
                );
              }
              return (
                <View key={spot.index} style={[style, { transform: [{ rotate: `${String(spot.tilt)}deg` }] }]} className="items-center justify-end">
                  {mark}
                </View>
              );
            })
          : null}
      </View>
      {/* The legend on the hill's own colour, under the sprouts: the number is right above it. */}
      {people === null ? null : (
        <View {...decorative} className="items-center bg-meadow px-4 pb-3">
          <Text variant="caption" tone="onBand" numeric className="text-center font-semibold">
            {each}
          </Text>
        </View>
      )}
    </View>
  );
}
