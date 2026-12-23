// EcoRise design tokens: the only source of colours, type, spacing, radius and motion in the
// apps (docs/frontend-guidelines.md section 4). The Tailwind preset (tailwind.ts) and the theme
// (theme.tsx) are built from these; nothing in a screen uses a raw value.
//
// Direction: a well-made field notebook. Paper-warm surfaces, ink-dark text, one living green
// accent; numbers that feel like a shared tally. Every text/background pair is checked for
// WCAG AA in test/tokens.test.ts, in both themes.

export type ColorScheme = "light" | "dark";

/** Every colour role, with one value per theme. */
export interface ColorTokens {
  /** The page: warm paper (light) or a night notebook (dark). */
  surface: string;
  /** Cards and sheets, one step up from the page (a tonal shift, not a shadow). */
  surfaceElevated: string;
  /** Wells, skeletons and pressed states, one step down. */
  surfaceSunken: string;
  /** Hairlines between layers (decorative, no contrast requirement). */
  borderSubtle: string;
  /** Input outlines and other borders that identify a control (3:1 against surfaces). */
  borderStrong: string;
  /** Ink: body text and headings. */
  text: string;
  /** Secondary text: hints, captions, timestamps. */
  textMuted: string;
  /** The one living green: primary actions, links, focus rings, the shared tally. */
  accent: string;
  /** A soft green wash behind selected choices. */
  accentSoft: string;
  /** Text and icons on `accent`. */
  onAccent: string;
  success: string;
  warning: string;
  danger: string;
  /** Text and icons on `danger` (destructive buttons). */
  onDanger: string;
  info: string;
}

export const colors: Record<ColorScheme, ColorTokens> = {
  light: {
    surface: "#F6F1E7",
    surfaceElevated: "#FFFBF3",
    surfaceSunken: "#ECE4D4",
    borderSubtle: "#DDD3C1",
    borderStrong: "#857A68",
    text: "#1F2A24",
    textMuted: "#5B584E",
    accent: "#2F6B3F",
    accentSoft: "#E1EADB",
    onAccent: "#FFFBF3",
    success: "#2E6A3A",
    warning: "#875500",
    danger: "#A3362A",
    onDanger: "#FFFBF3",
    info: "#2C5C85",
  },
  dark: {
    surface: "#161B17",
    surfaceElevated: "#1F261F",
    surfaceSunken: "#0F130F",
    borderSubtle: "#313B31",
    borderStrong: "#7A877A",
    text: "#EFE9DC",
    textMuted: "#B2AD9E",
    accent: "#8FCB8F",
    accentSoft: "#243526",
    onAccent: "#0F2414",
    success: "#8FCB8F",
    warning: "#E3B366",
    danger: "#F29A88",
    onDanger: "#2A0E09",
    info: "#9CC4E9",
  },
};

/**
 * Backgrounds for a public person's initials when they have no picture, picked
 * deterministically from the display name. Each pair is checked for AA. Anonymous people never
 * get one: they get the neutral placeholder.
 */
export const avatarPalette: Record<ColorScheme, readonly { background: string; foreground: string }[]> = {
  light: [
    { background: "#D7E6D2", foreground: "#1F3D27" },
    { background: "#F0DCC4", foreground: "#4A2E10" },
    { background: "#D3E0EA", foreground: "#1B3550" },
    { background: "#E8D5DC", foreground: "#4A2333" },
    { background: "#E6E0C2", foreground: "#3D3612" },
  ],
  dark: [
    { background: "#2C4632", foreground: "#DCEFD8" },
    { background: "#4D3820", foreground: "#F5E3CC" },
    { background: "#24394D", foreground: "#D6E6F3" },
    { background: "#47293A", foreground: "#F2DCE5" },
    { background: "#423D1F", foreground: "#EFE9C9" },
  ],
};

/**
 * Text roles that must meet WCAG AA (4.5:1) on each surface they can sit on, and non-text
 * roles that must meet 3:1 (WCAG 1.4.11). The contrast test walks this list.
 */
export const contrastPairs: readonly {
  foreground: keyof ColorTokens;
  background: keyof ColorTokens;
  minimum: 4.5 | 3;
}[] = [
  ...(["text", "textMuted", "accent", "success", "warning", "danger", "info"] as const).flatMap((foreground) =>
    (["surface", "surfaceElevated", "surfaceSunken"] as const).map((background) => ({
      foreground,
      background,
      minimum: 4.5 as const,
    })),
  ),
  { foreground: "text", background: "accentSoft", minimum: 4.5 },
  { foreground: "accent", background: "accentSoft", minimum: 4.5 },
  { foreground: "onAccent", background: "accent", minimum: 4.5 },
  { foreground: "onDanger", background: "danger", minimum: 4.5 },
  { foreground: "borderStrong", background: "surface", minimum: 3 },
  { foreground: "borderStrong", background: "surfaceElevated", minimum: 3 },
  { foreground: "accent", background: "surface", minimum: 3 },
];

/** Font families, by the names expo-font registers (@expo-google-fonts/fraunces and /inter). */
export const fonts = {
  /** Headings and the big shared numbers: Fraunces, a humanist serif. */
  display: "Fraunces_600SemiBold",
  displayRegular: "Fraunces_400Regular",
  /** Everything else: Inter. */
  body: "Inter_400Regular",
  bodyMedium: "Inter_500Medium",
  bodySemibold: "Inter_600SemiBold",
} as const;

/** The type scale (px): 12/14/16/20/24/32/48, each with its line height and tracking. */
export const typeScale = {
  caption: { fontSize: 12, lineHeight: 16, letterSpacing: 0.2 },
  small: { fontSize: 14, lineHeight: 20, letterSpacing: 0 },
  body: { fontSize: 16, lineHeight: 24, letterSpacing: 0 },
  subheading: { fontSize: 20, lineHeight: 28, letterSpacing: -0.1 },
  heading: { fontSize: 24, lineHeight: 32, letterSpacing: -0.3 },
  title: { fontSize: 32, lineHeight: 40, letterSpacing: -0.6 },
  display: { fontSize: 48, lineHeight: 56, letterSpacing: -1 },
} as const;

export type TypeStep = keyof typeof typeScale;

/** The 4 px grid. Tailwind's spacing scale is replaced by exactly these steps. */
export const spacing = {
  0: 0,
  1: 4,
  2: 8,
  3: 12,
  4: 16,
  6: 24,
  8: 32,
  12: 48,
  16: 64,
} as const;

/** One radius scale: controls (sm), cards (md), sheets and big panels (lg), pills (full). */
export const radius = {
  none: 0,
  sm: 6,
  md: 12,
  lg: 20,
  full: 9999,
} as const;

/** Sizes that aren't spacing: the minimum touch target and the readable content width. */
export const sizes = {
  /** 44 x 44 pt minimum for anything tappable (WCAG 2.5.5, Apple HIG). */
  touch: 44,
  /** The widest a column of reading content gets on large screens. */
  content: 640,
  /** Icons next to a label (tab bar). */
  icon: 22,
  avatarSmall: 32,
  avatarMedium: 48,
  avatarLarge: 72,
} as const;

/** Motion: short and purposeful; everything here turns off with the system's reduce motion. */
export const motion = {
  duration: {
    fast: 120,
    base: 200,
    slow: 320,
    /** The shared tally counting up to its new value. */
    tally: 900,
  },
  /** How far a control shrinks while pressed. */
  pressScale: 0.97,
  /** For sheets and modals. */
  spring: { damping: 18, stiffness: 220, mass: 1 },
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
