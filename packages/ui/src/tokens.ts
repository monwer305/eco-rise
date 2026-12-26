// EcoRise design tokens: the only source of colours, type, spacing, radius and motion in the
// apps (docs/frontend-guidelines.md section 4). The Tailwind preset (tailwind.ts) and the theme
// (theme.tsx) are built from these; nothing in a screen uses a raw value.
//
// Direction: "Forest & Lime", a confident green like a park in full sun. A deep forest hero band
// holds the shared number in lime, on a flat warm off-white page with white cards; actions are
// forest with a lime label. Dark mode is a night forest with the same lime, its band brighter
// than the page. Three tints are used sparingly for categories (sky, sun, leaf). Colour never
// carries meaning alone (every tint comes with an icon and a label), and every text/background
// pair is checked for WCAG AA in test/tokens.test.ts, in both themes.

export type ColorScheme = "light" | "dark";

/** Every colour role, with one value per theme. */
export interface ColorTokens {
  /**
   * The page's flat colour (warm off-white, light; a night forest, dark): what shows wherever the
   * canvas isn't drawn.
   */
  surface: string;
  /** The page canvas behind every screen, top to bottom (flat today: both equal `surface`). */
  canvasFrom: string;
  canvasTo: string;
  /** Cards and sheets, one step up from the page (with a quiet shadow). */
  surfaceElevated: string;
  /** Wells, skeletons, inputs' backgrounds and pressed states, one step down. */
  surfaceSunken: string;
  /** Hairlines between layers (decorative); in light mode a card's edge (`layerPairs`). */
  borderSubtle: string;
  /** Input outlines and other borders that identify a control (3:1 against surfaces). */
  borderStrong: string;
  /** Ink: body text and headings. */
  text: string;
  /** Secondary text: hints, captions, timestamps. */
  textMuted: string;
  /** The leaf green: links, quiet buttons, focus rings, the big shared numbers off the band. */
  accent: string;
  /** A soft green wash behind selected choices and highlights. */
  accentSoft: string;
  /** `accentSoft` with a pointer over it (secondary buttons). */
  softHover: string;
  /** The forest fill of primary actions (lime in dark mode). */
  primary: string;
  /** Text and icons on `primary`. */
  onPrimary: string;
  /** `primary` with a pointer over it. */
  primaryHover: string;
  success: string;
  warning: string;
  /** Real errors only: nothing else is red. */
  danger: string;
  /** Text and icons on `danger` (destructive buttons). */
  onDanger: string;
  info: string;
  /** Sky tint (transport, water): `sky` for its icon, `skySoft` for its background. */
  sky: string;
  skySoft: string;
  /** Pale sun tint (energy, food). Never a bright yellow. */
  sun: string;
  sunSoft: string;
  /** Leaf tint (nature, waste). */
  leaf: string;
  leafSoft: string;
  /** The soft colour field behind the big moments, from its top-left to its bottom-right. */
  fieldFrom: string;
  fieldTo: string;
  /** The hero band at the top of Together and Me: one green, from its top-left to bottom-right. */
  band: string;
  bandTo: string;
  /** Text and icons on the band (secondary lines too: one type step smaller, never grey). */
  onBand: string;
  /** The big shared number and the meadow's sprouts on the band. */
  bandAccent: string;
  /** The meadow's hill at the foot of the band. */
  meadow: string;
  /** The scene's two hills behind it: the farthest, and the middle one. */
  /** The impact tiles, one colour per metric, and all that's written on them. */
  impactCo2: string;
  impactWater: string;
  impactWaste: string;
  impactTrees: string;
  onImpact: string;
  meadowFar: string;
  meadowMid: string;
  /** The scene's flowers (decorative). */
  flowerSky: string;
  flowerSun: string;
  /** The period switch's track on the band: a light pill (its labels are `text`, never `onBand`). */
  bandTrack: string;
  /**
   * A selected segment's fill: 3:1 against both tracks it sits on (surfaceSunken, bandTrack),
   * so the choice shows without a border (WCAG 1.4.11). `primary` was 2.1:1 on the track.
   */
  selected: string;
  /** Text on `selected` (4.5:1). */
  onSelected: string;
  /** The community goal's bar: the part already done (3:1 on its track and on the card). */
  goalFill: string;
  /** The rest of the bar, a well in the card (reads apart from the card, 1.2:1). */
  goalTrack: string;
  /** Shadows (decorative): the colour, used at a low opacity. */
  shadow: string;
}

export const colors: Record<ColorScheme, ColorTokens> = {
  light: {
    surface: "#F6F7F2",
    canvasFrom: "#F6F7F2",
    canvasTo: "#F6F7F2",
    surfaceElevated: "#FFFFFF",
    surfaceSunken: "#ECEFE6",
    borderSubtle: "#D5DBCB",
    borderStrong: "#5E7251",
    text: "#132A0B",
    textMuted: "#45573A",
    accent: "#2A6410",
    accentSoft: "#E8F7CF",
    softHover: "#BED7A5",
    primary: "#163300",
    onPrimary: "#9FE870",
    primaryHover: "#354F20",
    success: "#2A6410",
    warning: "#7F4E00",
    danger: "#B3261E",
    onDanger: "#FFFFFF",
    info: "#1C5A92",
    sky: "#1C5E94",
    skySoft: "#D9EAF8",
    sun: "#7F4E00",
    sunSoft: "#FFE6A6",
    leaf: "#2A6410",
    leafSoft: "#DDF3C4",
    fieldFrom: "#F1F9E2",
    fieldTo: "#E6F6CF",
    band: "#163300",
    bandTo: "#1F4A0C",
    onBand: "#F3FBE8",
    bandAccent: "#9FE870",
    meadow: "#2B5A14",
    impactCo2: "#FFE6A6",
    impactWater: "#D9EAF8",
    impactWaste: "#DDF3C4",
    impactTrees: "#9FE870",
    onImpact: "#132A0B",
    meadowFar: "#234F0F",
    meadowMid: "#255210",
    flowerSky: "#D9EAF8",
    flowerSun: "#FFE6A6",
    bandTrack: "#F3FBE8",
    selected: "#163300",
    onSelected: "#FFFFFF",
    goalFill: "#2A6410",
    goalTrack: "#DCEDC2",
    shadow: "#132A0B",
  },
  dark: {
    surface: "#0F1D09",
    canvasFrom: "#0F1D09",
    canvasTo: "#0F1D09",
    surfaceElevated: "#1E3115",
    surfaceSunken: "#08120A",
    borderSubtle: "#2A3D20",
    borderStrong: "#7A9469",
    text: "#EEF7E4",
    textMuted: "#B1C3A3",
    accent: "#AEEB85",
    accentSoft: "#26401A",
    softHover: "#446632",
    primary: "#9FE870",
    onPrimary: "#163300",
    primaryHover: "#ABEB81",
    success: "#AEEB85",
    warning: "#F2C266",
    danger: "#FF9C8F",
    onDanger: "#2A0905",
    info: "#93C6F2",
    sky: "#93C6F2",
    skySoft: "#173650",
    sun: "#F2C870",
    sunSoft: "#3B2F10",
    leaf: "#B8E38A",
    leafSoft: "#243F19",
    fieldFrom: "#15270D",
    fieldTo: "#1A3110",
    band: "#1E4510",
    bandTo: "#275A14",
    onBand: "#F3FBE8",
    bandAccent: "#9FE870",
    meadow: "#163300",
    impactCo2: "#F2C870",
    impactWater: "#93C6F2",
    impactWaste: "#B8E38A",
    impactTrees: "#AEEB85",
    onImpact: "#163300",
    meadowFar: "#386E21",
    meadowMid: "#1E460A",
    flowerSky: "#93C6F2",
    flowerSun: "#F2C870",
    bandTrack: "#0F2606",
    selected: "#9FE870",
    onSelected: "#163300",
    goalFill: "#9FE870",
    goalTrack: "#08120A",
    shadow: "#000000",
  },
};

/** The tints, for categories and highlights: a colour for the icon and a soft background. */
export type Tint = "green" | "sky" | "sun" | "leaf" | "neutral";

export const tintRoles: Record<Tint, { icon: keyof ColorTokens; background: keyof ColorTokens }> = {
  green: { icon: "accent", background: "accentSoft" },
  sky: { icon: "sky", background: "skySoft" },
  sun: { icon: "sun", background: "sunSoft" },
  leaf: { icon: "leaf", background: "leafSoft" },
  neutral: { icon: "textMuted", background: "surfaceSunken" },
};

const surfaces = ["surface", "surfaceElevated", "surfaceSunken"] as const;

/**
 * Text roles that must meet WCAG AA (4.5:1) on each surface they can sit on, and non-text
 * roles that must meet 3:1 (WCAG 1.4.11). The contrast test walks this list.
 */
export const contrastPairs: readonly {
  foreground: keyof ColorTokens;
  background: keyof ColorTokens;
  /** 4.5 text, 3 non-text (WCAG 1.4.11), 1.2 a layer that must read apart (see also `layerPairs`). */
  minimum: 4.5 | 3 | 1.2;
}[] = [
  ...(["text", "textMuted", "accent", "success", "warning", "danger", "info"] as const).flatMap((foreground) =>
    surfaces.map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  // Text over the soft colour field, checked at both ends (its worst point is one of them).
  ...(["text", "textMuted", "accent"] as const).flatMap((foreground) =>
    (["fieldFrom", "fieldTo"] as const).map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  // The page canvas, at both ends of its gradient: text, muted text and links, the focus ring.
  // How cards read apart from it differs by theme: `layerPairs`.
  ...(["text", "textMuted", "accent"] as const).flatMap((foreground) =>
    (["canvasFrom", "canvasTo"] as const).map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  ...(["canvasFrom", "canvasTo"] as const).flatMap((background) => [
    { foreground: "accent" as const, background, minimum: 3 as const },
    { foreground: "borderStrong" as const, background, minimum: 3 as const },
  ]),
  { foreground: "text", background: "accentSoft", minimum: 4.5 },
  { foreground: "accent", background: "accentSoft", minimum: 4.5 },
  { foreground: "onPrimary", background: "primary", minimum: 4.5 },
  // With a pointer over them: buttons, and rows (which turn accentSoft).
  { foreground: "onPrimary", background: "primaryHover", minimum: 4.5 },
  { foreground: "text", background: "softHover", minimum: 4.5 },
  { foreground: "textMuted", background: "accentSoft", minimum: 4.5 },
  { foreground: "onDanger", background: "danger", minimum: 4.5 },
  // Category chips: the label is ink on the tint, the icon is the tint's colour (3:1).
  ...(["skySoft", "sunSoft", "leafSoft", "accentSoft"] as const).map((background) => ({
    foreground: "text" as const,
    background,
    minimum: 4.5 as const,
  })),
  { foreground: "sky", background: "skySoft", minimum: 4.5 },
  { foreground: "sun", background: "sunSoft", minimum: 4.5 },
  { foreground: "leaf", background: "leafSoft", minimum: 4.5 },
  ...(["sky", "sun", "leaf"] as const).flatMap((foreground) =>
    surfaces.map((background) => ({ foreground, background, minimum: 3 as const })),
  ),
  ...surfaces.map((background) => ({ foreground: "borderStrong" as const, background, minimum: 3 as const })),
  // The focus ring (accent) and selected fills must stand out from the page (3:1).
  ...surfaces.map((background) => ({ foreground: "accent" as const, background, minimum: 3 as const })),
  { foreground: "accent", background: "fieldFrom", minimum: 3 },
  { foreground: "accent", background: "fieldTo", minimum: 3 },
  // The hero band: text at both ends of its gradient, the big number, the meadow's sprouts.
  ...(["onBand", "bandAccent"] as const).flatMap((foreground) =>
    (["band", "bandTo"] as const).map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  ...(["impactCo2", "impactWater", "impactWaste", "impactTrees"] as const).map((background) => ({ foreground: "onImpact" as const, background, minimum: 4.5 as const })),
  { foreground: "bandAccent", background: "meadow", minimum: 3 },
  { foreground: "onBand", background: "meadow", minimum: 4.5 },
  // The scene: sprouts on every hill, and words the far hill can rise behind (large text sizes).
  { foreground: "bandAccent", background: "meadowFar", minimum: 3 },
  { foreground: "bandAccent", background: "meadowMid", minimum: 3 },
  { foreground: "onBand", background: "meadowFar", minimum: 4.5 },
  // The period switch: labels on both tracks, and the selected segment (fill 3:1 against the
  // track it sits on, its label 4.5:1 on the fill). A state shown by colour alone needs both.
  // Unselected labels are `text` (Choice's Segment), so `onBand` is never drawn on the track.
  { foreground: "text", background: "bandTrack", minimum: 4.5 },
  ...(["surfaceSunken", "bandTrack"] as const).map((background) => ({ foreground: "selected" as const, background, minimum: 3 as const })),
  { foreground: "onSelected", background: "selected", minimum: 4.5 },
  // The community goal's bar, in a card: the done part 3:1 on the track and the card, the track
  // a well that reads apart from the card.
  ...(["goalTrack", "surfaceElevated"] as const).map((background) => ({ foreground: "goalFill" as const, background, minimum: 3 as const })),
  { foreground: "goalTrack", background: "surfaceElevated", minimum: 1.2 },
];

/**
 * What sets a card apart from the page, at least 1.2:1 (decorative, our own rule, not WCAG).
 * Dark: its fill. Light: white on the off-white page is only 1.08:1, so its hairline does it,
 * against the page and the card, together with `shadows.light.card` (Card draws both).
 */
export const layerPairs: Record<ColorScheme, readonly { layer: keyof ColorTokens; background: keyof ColorTokens }[]> = {
  light: (["canvasFrom", "canvasTo", "surfaceElevated"] as const).map((background) => ({ layer: "borderSubtle", background })),
  dark: (["canvasFrom", "canvasTo"] as const).map((background) => ({ layer: "surfaceElevated", background })),
};

/**
 * Font families, by the names expo-font registers (@expo-google-fonts/figtree, SIL OFL). Figtree
 * replaced Plus Jakarta Sans, whose space (0.17 em) ran words together; Figtree's is 0.23-0.25 em.
 */
export const fonts = {
  /** The big shared numbers and the title: Figtree, a friendly, open geometric sans. */
  display: "Figtree_800ExtraBold",
  /** Headings. */
  heading: "Figtree_700Bold",
  /** Everything else. */
  body: "Figtree_400Regular",
  bodyMedium: "Figtree_500Medium",
  bodySemibold: "Figtree_600SemiBold",
} as const;

/**
 * The type scale (px): 12/13/15/17/22/28/44, each with its line height and tracking, and the
 * `hero` step (60, phones 52) for the band's big shared number only.
 */
export const typeScale = {
  caption: { fontSize: 12, lineHeight: 16, letterSpacing: 0.2 },
  small: { fontSize: 13, lineHeight: 18, letterSpacing: 0 },
  body: { fontSize: 15, lineHeight: 22, letterSpacing: 0 },
  subheading: { fontSize: 17, lineHeight: 24, letterSpacing: -0.1 },
  heading: { fontSize: 22, lineHeight: 28, letterSpacing: -0.3 },
  title: { fontSize: 28, lineHeight: 34, letterSpacing: -0.6 },
  display: { fontSize: 44, lineHeight: 50, letterSpacing: -1.2 },
  /** The band's big number on wide screens (from `sizes.wide`). */
  hero: { fontSize: 60, lineHeight: 64, letterSpacing: -1.8 },
  /** The band's big number on phones. */
  heroPhone: { fontSize: 52, lineHeight: 56, letterSpacing: -1.5 },
} as const;

export type TypeStep = keyof typeof typeScale;

/** The 4 px grid. Tailwind's spacing scale is replaced by exactly these steps. */
export const spacing = {
  0: 0,
  1: 4,
  2: 8,
  3: 12,
  4: 16,
  5: 20,
  6: 24,
  8: 32,
  10: 40,
  12: 48,
  16: 64,
} as const;

/** One radius scale: small marks (sm), controls (md), cards (lg), hero panels (xl), pills (full). */
export const radius = {
  none: 0,
  sm: 8,
  md: 14,
  lg: 20,
  xl: 28,
  full: 9999,
} as const;

/**
 * Quiet depth: a near shadow and a soft far one, at a low opacity of `shadow`. CSS box-shadow
 * syntax, which React Native (0.76+) and the web both draw.
 */
export const shadows: Record<ColorScheme, { card: string; raised: string }> = {
  light: {
    card: "0px 1px 2px rgba(19, 42, 11, 0.07), 0px 8px 24px rgba(19, 42, 11, 0.08)",
    raised: "0px 2px 4px rgba(19, 42, 11, 0.07), 0px 12px 32px rgba(19, 42, 11, 0.11)",
  },
  dark: {
    card: "0px 1px 2px rgba(0, 0, 0, 0.35), 0px 8px 24px rgba(0, 0, 0, 0.25)",
    raised: "0px 2px 6px rgba(0, 0, 0, 0.4), 0px 16px 40px rgba(0, 0, 0, 0.35)",
  },
};

/** Sizes that aren't spacing: the minimum touch target and the readable content width. */
export const sizes = {
  /** 44 x 44 pt minimum for anything tappable (WCAG 2.5.5, Apple HIG). */
  touch: 44,
  /** The widest a column of reading content gets on large screens. */
  content: 640,
  /** The widest a page gets on desktop (two columns). */
  page: 1080,
  /** From this window width on, the app has a side navigation and wider layouts. */
  wide: 900,
  /** The side navigation's width on wide screens. */
  sideNav: 256,
  /** The widest a segmented switch gets on wide screens (phones: the full width). */
  switch: 440,
  /** From this window width on, the impact tiles share one row under the band; from the next, they stand in it. */
  tilesRow: 1080,
  tilesWide: 1220,
  /** The raised Log button in the phone tab bar (the main action), its border included. */
  tabAction: 56,
  /** Icons next to a label (tab bar). */
  icon: 22,
  avatarSmall: 32,
  avatarMedium: 48,
  avatarLarge: 72,
} as const;

/**
 * The scene at the foot of Together's band (`MeadowScene`): its height, how far it reaches up behind
 * the numbers, how much grass and how many flowers (decoration: never a count), the sprouts' sizes from
 * far to near, and the moon or sun in the band's top-right corner. Opacities are checked in the tests.
 */
export const meadowScene = {
  wide: { height: 240, overlap: 64, grass: 34, flowers: 11, near: 40, sky: { size: 76, top: 36, right: "9%" } },
  phone: { height: 140, overlap: 14, grass: 15, flowers: 4, near: 30, sky: { size: 46, top: 26, right: 28 } },
  far: 24,
  /** Sprouts and grass on the middle hill are a little fainter: they're farther away. */
  opacity: { farSprout: 0.86, grass: 0.42, farGrass: 0.34 },
  /** Plants within `reach` px of a pointer or finger lean up to `degrees` away, in `near` ms, and back up in `back`. */
  lean: { reach: 80, degrees: 8, near: 140, back: 600 },
  /** The one breeze per launch: `groups` of plants, the last starting `spread` ms after the first. */
  breeze: { groups: 6, duration: 3600, spread: 800 },
  /** The far hills sink a little as the page scrolls: a share of the scroll, over its first `over` px. */
  scroll: { far: 0.05, mid: 0.025, over: 240 },
  /** On phones narrower than this the moon would touch the intro. */
  skyFrom: 375,
  /** With the tiles in its corner, the moon stands beside the big number: this far down from the number's top. */
  skyBeside: -4,
} as const;

/**
 * An impact tile: its height (`inBand`, lower), its icon, the room for its name beside it, and how wide one
 * alone in a row, or all of them in the band, get (px). Hovered, it glows (alpha).
 */
export const impactTile = { minHeight: 150, inBand: 138, icon: 56, top: 52, alone: 404, opacity: { dark: 0.55, light: 0.8 }, glow: "4D" } as const;

/**
 * The strip of meadow under the log form and the moment after it (`MeadowGround`), your own sprout in
 * it, and the least room for the moment's words above it. The moon or sun goes when they need more
 * than `skyWords`: it would stand behind them.
 */
export const meadowGround = {
  height: 132,
  mine: 46,
  flower: 14,
  words: 300,
  skyWords: 228,
  /** The one under your profile, on Me: always as many plants (never a count), and its sprouts' sizes from far to near. */
  me: { wide: { height: 120, sprouts: 8, grass: 28, flowers: 8 }, phone: { height: 92, sprouts: 5, grass: 13, flowers: 4 }, sizes: [20, 34] },
} as const;

/**
 * A tile that opens an activity (`ActivityTile`), in px: its least height, padding, the middle and size
 * of the disc behind its picture, the picture, the `room` kept clear for them above the title (a longer
 * title makes the tile taller), and the hill behind the title: its height, and how far above the
 * title's end it stops. `gap` is between tiles. The opacities of the tint are checked in the tests.
 */
export const activityTile = {
  normal: {
    wide: { minHeight: 204, padding: 16, middle: 76, disc: 108, icon: 68, room: 122, hill: 58, above: 0 },
    phone: { minHeight: 188, padding: 12, middle: 62, disc: 88, icon: 56, room: 110, hill: 58, above: 14 },
  },
  small: {
    wide: { minHeight: 132, padding: 16, middle: 46, disc: 72, icon: 44, room: 70, hill: 44, above: 2 },
    phone: { minHeight: 132, padding: 12, middle: 42, disc: 64, icon: 40, room: 70, hill: 44, above: 14 },
  },
  gap: { wide: 16, phone: 12 },
  opacity: { disc: 0.15, hill: 0.13, edge: 0.22 },
  /** Hovered or focused: the tint's shadow (alpha). */
  glow: "33",
  /** One column on windows narrower than this, or with text larger than this. */
  single: { below: 340, fontScale: 1.3 },
} as const;

/** Motion: eases in and settles. Everything here turns off with the system's reduce motion. */
export const motion = {
  duration: {
    fast: 120,
    /** A hover lift or icon movement. */
    hover: 150,
    base: 200,
    slow: 320,
    /** The shared tally counting up to its new value. */
    tally: 900,
    /** The sprout after logging, growing and settling. */
    settle: 700,
    /** Each sprout growing in, and how long after the first one the last starts. */
    grow: 500,
    growSpread: 400,
    /** The community goal's bar, sliding in to its value. */
    bar: 900,
  },
  /**
   * After logging, in ms from the answer: the button fades, a seed (`size` px) falls from its place
   * (its middle `below` the ground's top, px: under the words however many there are) and lands, it's gone, and yours has grown by the end, with the
   * neighbours leaning in (degrees).
   */
  seedDrop: { duration: 1200, fade: 120, land: 660, gone: 720, grow: 650, lean: 9, below: 12, size: 14 },
  /** How far a control shrinks while pressed. */
  pressScale: 0.97,
  /** The same for a full-width row, where 0.97 would look like a jump. */
  rowPressScale: 0.985,
  /** With a pointer over them: a primary button or a tile rises (px), a badge or icon grows, a chevron or a tile's icon moves (px). */
  hover: { lift: 1, tile: 3, badge: 1.08, icon: 1.12, chevron: 3, across: 7, down: 5 },
  /** With a pointer over it or the keyboard on it, some of a tile's pictures turn or tip instead (degrees). */
  turn: { turns: 22, tips: -9 },
  /** The one curve: starts at once, eases out, never overshoots. */
  easeOut: [0.33, 1, 0.68, 1],
  /** For sheets and modals: settles without bouncing (critically damped). */
  spring: { damping: 26, stiffness: 220, mass: 1 },
} as const;

/** "#1F2A24" to "31 42 36", the form Tailwind's `rgb(var(--x) / <alpha-value>)` needs. */
export function hexToRgbChannels(hex: string): string {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match?.[1]) throw new Error(`Not a #RRGGBB colour: ${hex}`);
  const value = Number.parseInt(match[1], 16);
  return `${String((value >> 16) & 255)} ${String((value >> 8) & 255)} ${String(value & 255)}`;
}

/** The CSS variable each colour role is published under, e.g. `--color-surface-elevated`. */
export function colorVariable(role: keyof ColorTokens): string {
  return `--color-${role.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`;
}

/** A theme's colours as CSS variables (channels only), for NativeWind's `vars()`. */
export function colorVariables(scheme: ColorScheme): Record<string, string> {
  const result: Record<string, string> = {};
  const theme = colors[scheme];
  for (const role of Object.keys(theme) as (keyof ColorTokens)[]) {
    result[colorVariable(role)] = hexToRgbChannels(theme[role]);
  }
  return result;
}
