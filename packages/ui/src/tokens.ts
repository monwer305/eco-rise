// EcoRise design tokens: the only source of colours, type, spacing, radius and motion in the
// apps (docs/frontend-guidelines.md section 4). The Tailwind preset (tailwind.ts) and the theme
// (theme.tsx) are built from these; nothing in a screen uses a raw value.
//
// Direction: "fresh, kind, together", a bright morning outdoors. One lively green (a bright
// fill for actions, a deeper green for text and links), with three tints used sparingly for
// categories and highlights (sky, a pale sun, leaf). Soft colour fields lift the big moments;
// rounded shapes and quiet shadows keep it friendly. Colour never carries meaning alone (every
// tint comes with an icon and a label), and every text/background pair is checked for WCAG AA
// in test/tokens.test.ts, in both themes, including text over the soft fields at either end.

export type ColorScheme = "light" | "dark";

/** Every colour role, with one value per theme. */
export interface ColorTokens {
  /**
   * The page's flat colour, the canvas's top (mint, light; a deep forest night, dark): what
   * shows wherever the canvas gradient isn't drawn.
   */
  surface: string;
  /** The page canvas: a fixed vertical gradient behind every screen, mint (top) to sky (bottom). */
  canvasFrom: string;
  canvasTo: string;
  /** Cards and sheets, one step up from the page (with a quiet shadow). */
  surfaceElevated: string;
  /** Wells, skeletons, inputs' backgrounds and pressed states, one step down. */
  surfaceSunken: string;
  /** Hairlines between layers (decorative, no contrast requirement). */
  borderSubtle: string;
  /** Input outlines and other borders that identify a control (3:1 against surfaces). */
  borderStrong: string;
  /** Ink: body text and headings. */
  text: string;
  /** Secondary text: hints, captions, timestamps. */
  textMuted: string;
  /** The deeper green: links, quiet buttons, focus rings, the big shared numbers. */
  accent: string;
  /** A soft green wash behind selected choices and highlights. */
  accentSoft: string;
  /** The bright green fill of primary actions and selected controls. */
  primary: string;
  /** Text and icons on `primary`. */
  onPrimary: string;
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
  /** The period switch's track on the band (lighter than the band, the selected fill 3:1 on it). */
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
    surface: "#CFF0DC",
    canvasFrom: "#CFF0DC",
    // Not #D3E9F8: the sky card header (skySoft #D3E8F8) ran into it.
    canvasTo: "#D6ECF6",
    surfaceElevated: "#FFFFFF",
    // The designer's #C2E8D0 left accent text 4.41:1 and warning 4.44:1 on it: one step lighter.
    surfaceSunken: "#C6EBD3",
    borderSubtle: "#C9E3D2",
    borderStrong: "#6F8276",
    text: "#10241A",
    textMuted: "#4A5D51",
    accent: "#1A7340",
    accentSoft: "#DCF2E1",
    primary: "#2FB463",
    onPrimary: "#04250F",
    success: "#1A7340",
    warning: "#8A5A00",
    danger: "#B3261E",
    onDanger: "#FFFFFF",
    info: "#1F5F99",
    sky: "#24679C",
    skySoft: "#D3E8F8",
    sun: "#8A5A00",
    sunSoft: "#FFEBB8",
    leaf: "#2E6618",
    leafSoft: "#DDEFC4",
    fieldFrom: "#E2F1FC",
    fieldTo: "#E3F6E3",
    band: "#2FB463",
    bandTo: "#45C777",
    onBand: "#04250F",
    bandAccent: "#04250F",
    meadow: "#A8E6BE",
    bandTrack: "#E3F6E9",
    selected: "#1A7340",
    onSelected: "#FFFFFF",
    goalFill: "#1A7340",
    goalTrack: "#C6EBD3",
    shadow: "#10241A",
  },
  dark: {
    surface: "#0C2619",
    canvasFrom: "#0C2619",
    canvasTo: "#0A1C26",
    surfaceElevated: "#1D3428",
    surfaceSunken: "#07170F",
    borderSubtle: "#243629",
    borderStrong: "#71907C",
    text: "#E9F5EC",
    textMuted: "#A5BAAC",
    accent: "#7EDB9F",
    accentSoft: "#173A25",
    primary: "#5CD68A",
    onPrimary: "#04250F",
    success: "#7EDB9F",
    warning: "#F0C068",
    danger: "#FF9C8F",
    onDanger: "#2A0905",
    info: "#8EC5F5",
    sky: "#8EC5F5",
    skySoft: "#17364D",
    sun: "#F0C870",
    sunSoft: "#3A2F12",
    leaf: "#B3DD82",
    leafSoft: "#223D1B",
    fieldFrom: "#0F2738",
    fieldTo: "#11301E",
    band: "#174D2E",
    bandTo: "#1C5E37",
    onBand: "#E9F5EC",
    bandAccent: "#9BE8B6",
    meadow: "#24704A",
    bandTrack: "#0F3520",
    selected: "#7EDB9F",
    onSelected: "#04250F",
    goalFill: "#9BE8B6",
    goalTrack: "#0F2419",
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
  /** 4.5 text, 3 non-text (WCAG 1.4.11), 1.2 a layer that must read apart from the page. */
  minimum: 4.5 | 3 | 1.2;
}[] = [
  ...(["text", "textMuted", "accent", "success", "warning", "danger", "info"] as const).flatMap((foreground) =>
    surfaces.map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  // Text over the soft colour field, checked at both ends (its worst point is one of them).
  ...(["text", "textMuted", "accent"] as const).flatMap((foreground) =>
    (["fieldFrom", "fieldTo"] as const).map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  // The page canvas, at both ends of its gradient: text, muted text and links, the focus ring,
  // and cards (white / forest green) still read apart from it.
  ...(["text", "textMuted", "accent"] as const).flatMap((foreground) =>
    (["canvasFrom", "canvasTo"] as const).map((background) => ({ foreground, background, minimum: 4.5 as const })),
  ),
  ...(["canvasFrom", "canvasTo"] as const).flatMap((background) => [
    { foreground: "accent" as const, background, minimum: 3 as const },
    { foreground: "borderStrong" as const, background, minimum: 3 as const },
    { foreground: "surfaceElevated" as const, background, minimum: 1.2 as const },
  ]),
  { foreground: "text", background: "accentSoft", minimum: 4.5 },
  { foreground: "accent", background: "accentSoft", minimum: 4.5 },
  { foreground: "onPrimary", background: "primary", minimum: 4.5 },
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
  { foreground: "bandAccent", background: "meadow", minimum: 3 },
  { foreground: "onBand", background: "meadow", minimum: 4.5 },
  // The period switch: labels on both tracks, and the selected segment (fill 3:1 against the
  // track it sits on, its label 4.5:1 on the fill). A state shown by colour alone needs both.
  ...(["text", "onBand"] as const).map((foreground) => ({ foreground, background: "bandTrack" as const, minimum: 4.5 as const })),
  ...(["surfaceSunken", "bandTrack"] as const).map((background) => ({ foreground: "selected" as const, background, minimum: 3 as const })),
  { foreground: "onSelected", background: "selected", minimum: 4.5 },
  // The community goal's bar, in a card: the done part 3:1 on the track and the card, the track
  // a well that reads apart from the card.
  ...(["goalTrack", "surfaceElevated"] as const).map((background) => ({ foreground: "goalFill" as const, background, minimum: 3 as const })),
  { foreground: "goalTrack", background: "surfaceElevated", minimum: 1.2 },
];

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

/** The type scale (px): 12/13/15/17/22/28/44, each with its line height and tracking. */
export const typeScale = {
  caption: { fontSize: 12, lineHeight: 16, letterSpacing: 0.2 },
  small: { fontSize: 13, lineHeight: 18, letterSpacing: 0 },
  body: { fontSize: 15, lineHeight: 22, letterSpacing: 0 },
  subheading: { fontSize: 17, lineHeight: 24, letterSpacing: -0.1 },
  heading: { fontSize: 22, lineHeight: 28, letterSpacing: -0.3 },
  title: { fontSize: 28, lineHeight: 34, letterSpacing: -0.6 },
  display: { fontSize: 44, lineHeight: 50, letterSpacing: -1.2 },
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
    card: "0px 1px 2px rgba(16, 36, 26, 0.06), 0px 8px 24px rgba(16, 36, 26, 0.08)",
    raised: "0px 2px 4px rgba(16, 36, 26, 0.06), 0px 12px 32px rgba(16, 36, 26, 0.10)",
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
  /** The narrowest a metric tile gets before tiles wrap to the next row. */
  tile: 150,
  /** Icons next to a label (tab bar). */
  icon: 22,
  avatarSmall: 32,
  avatarMedium: 48,
  avatarLarge: 72,
} as const;

/** Motion: eases in and settles. Everything here turns off with the system's reduce motion. */
export const motion = {
  duration: {
    fast: 120,
    base: 200,
    slow: 320,
    /** The shared tally counting up to its new value. */
    tally: 900,
    /** The sprout after logging, growing and settling. */
    settle: 700,
  },
  /** How far a control shrinks while pressed. */
  pressScale: 0.97,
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
