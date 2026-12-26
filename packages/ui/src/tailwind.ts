// The Tailwind preset NativeWind compiles: every colour, size, radius and font comes from
// tokens.ts, and Tailwind's own scales are replaced (not extended), so a class outside the
// tokens doesn't exist. Colours are CSS variables set per theme by <ThemeProvider>.
import { colorVariable, colors, fonts, radius, sizes, spacing, typeScale, type ColorTokens } from "./tokens";

type ColorName =
  | "surface"
  | "canvas-from"
  | "canvas-to"
  | "surface-elevated"
  | "surface-sunken"
  | "border-subtle"
  | "border-strong"
  | "ink"
  | "ink-muted"
  | "accent"
  | "accent-soft"
  | "soft-hover"
  | "primary"
  | "primary-hover"
  | "on-primary"
  | "success"
  | "warning"
  | "danger"
  | "on-danger"
  | "info"
  | "sky"
  | "sky-soft"
  | "sun"
  | "sun-soft"
  | "leaf"
  | "leaf-soft"
  | "field-from"
  | "field-to"
  | "band"
  | "band-to"
  | "on-band"
  | "band-accent"
  | "meadow"
  | "impact-co2"
  | "impact-water"
  | "impact-waste"
  | "impact-trees"
  | "on-impact"
  | "meadow-far"
  | "meadow-mid"
  | "flower-sky"
  | "flower-sun"
  | "band-track"
  | "selected"
  | "on-selected"
  | "goal-fill"
  | "goal-track"
  | "shadow";

/** Class-name colour (`bg-surface`, `text-ink-muted`) to token role. */
export const colorClassNames: Record<ColorName, keyof ColorTokens> = {
  surface: "surface",
  "canvas-from": "canvasFrom",
  "canvas-to": "canvasTo",
  "surface-elevated": "surfaceElevated",
  "surface-sunken": "surfaceSunken",
  "border-subtle": "borderSubtle",
  "border-strong": "borderStrong",
  ink: "text",
  "ink-muted": "textMuted",
  accent: "accent",
  "accent-soft": "accentSoft",
  "soft-hover": "softHover",
  primary: "primary",
  "primary-hover": "primaryHover",
  "on-primary": "onPrimary",
  success: "success",
  warning: "warning",
  danger: "danger",
  "on-danger": "onDanger",
  info: "info",
  sky: "sky",
  "sky-soft": "skySoft",
  sun: "sun",
  "sun-soft": "sunSoft",
  leaf: "leaf",
  "leaf-soft": "leafSoft",
  "field-from": "fieldFrom",
  "field-to": "fieldTo",
  band: "band",
  "band-to": "bandTo",
  "on-band": "onBand",
  "band-accent": "bandAccent",
  meadow: "meadow",
  "impact-co2": "impactCo2",
  "impact-water": "impactWater",
  "impact-waste": "impactWaste",
  "impact-trees": "impactTrees",
  "on-impact": "onImpact",
  "meadow-far": "meadowFar",
  "meadow-mid": "meadowMid",
  "flower-sky": "flowerSky",
  "flower-sun": "flowerSun",
  "band-track": "bandTrack",
  selected: "selected",
  "on-selected": "onSelected",
  "goal-fill": "goalFill",
  "goal-track": "goalTrack",
  shadow: "shadow",
};

function px(value: number): string {
  return `${String(value)}px`;
}

function mapValues(source: Record<string, number>): Record<string, string> {
  return Object.fromEntries(Object.entries(source).map(([key, value]) => [key, px(value)]));
}

const colorTheme: Record<string, string> = { transparent: "transparent" };
for (const [name, role] of Object.entries(colorClassNames)) {
  colorTheme[name] = `rgb(var(${colorVariable(role)}) / <alpha-value>)`;
}

const fontSize = Object.fromEntries(
  Object.entries(typeScale).map(([step, value]) => [
    step,
    [px(value.fontSize), { lineHeight: px(value.lineHeight), letterSpacing: px(value.letterSpacing) }],
  ]),
);

/** Spread into `presets: [ecoRisePreset]` in the app's tailwind.config. */
export const ecoRisePreset = {
  darkMode: "class" as const,
  theme: {
    colors: colorTheme,
    spacing: { ...mapValues(spacing), px: "1px" },
    borderRadius: mapValues(radius),
    fontSize,
    fontFamily: {
      display: [fonts.display],
      heading: [fonts.heading],
      sans: [fonts.body],
      medium: [fonts.bodyMedium],
      semibold: [fonts.bodySemibold],
    },
    extend: {
      minHeight: { touch: px(sizes.touch) },
      minWidth: { touch: px(sizes.touch) },
      maxWidth: { content: px(sizes.content), page: px(sizes.page), switch: px(sizes.switch) },
      borderWidth: { hairline: "1px" },
    },
  },
};

/** Light values, for tooling that needs a plain colour (e.g. the web manifest). */
export const lightColors = colors.light;
