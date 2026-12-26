// Text in the type scale. The variant sets size and face; the tone sets the colour (so two
// colour classes never fight). Headings are announced as headings.
import type { ComponentRef, Ref } from "react";
import { Platform, Text as RNText, type TextProps as RNTextProps } from "react-native";

export type TextVariant = "hero" | "heroPhone" | "display" | "title" | "heading" | "subheading" | "body" | "small" | "caption" | "label";
export type TextTone = "default" | "muted" | "accent" | "success" | "warning" | "danger" | "info" | "onPrimary" | "onDanger" | "onBand" | "bandAccent" | "onSelected" | "onImpact";

const variantClass: Record<TextVariant, string> = {
  hero: "font-display text-hero",
  heroPhone: "font-display text-heroPhone",
  display: "font-display text-display",
  title: "font-display text-title",
  heading: "font-heading text-heading",
  subheading: "font-semibold text-subheading",
  body: "font-sans text-body",
  small: "font-sans text-small",
  caption: "font-sans text-caption",
  label: "font-semibold text-small",
};

const toneClass: Record<TextTone, string> = {
  default: "text-ink",
  muted: "text-ink-muted",
  accent: "text-accent",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
  onPrimary: "text-on-primary",
  onBand: "text-on-band",
  bandAccent: "text-band-accent",
  onSelected: "text-on-selected",
  onImpact: "text-on-impact",
  onDanger: "text-on-danger",
};

/**
 * Web: a long unbroken word (a pasted link, "Supercalifragilistic...") wraps instead of pushing
 * the layout wider than a 320 px phone; `anywhere` also lets a flex item shrink below it. iOS and
 * Android already break such words.
 */
const wrapClass = Platform.OS === "web" ? "[overflow-wrap:anywhere]" : "";

const headings: ReadonlySet<TextVariant> = new Set(["display", "title", "heading"]);

/**
 * Large text may grow with the system font size, but not so far that it can't fit a phone: the
 * hero number is already 52-60 px, so it grows least (a 320 px phone fits "9,999" or "1.2M").
 */
const maxScale: Partial<Record<TextVariant, number>> = { hero: 1.3, heroPhone: 1.3, display: 1.6, title: 1.8, heading: 2 };

export interface TextProps extends RNTextProps {
  /** React 19 passes `ref` as a prop; it reaches the native text (e.g. to move focus to a heading). */
  ref?: Ref<ComponentRef<typeof RNText>>;
  variant?: TextVariant;
  tone?: TextTone;
  /** Tabular figures: for every metric and counter, so digits don't jump as they change. */
  numeric?: boolean;
  className?: string;
}

export function Text({ variant = "body", tone, numeric = false, className, ...props }: TextProps) {
  const colour = toneClass[tone ?? (variant === "caption" ? "muted" : "default")];
  const classes = [variantClass[variant], colour, numeric ? "tabular-nums" : "", wrapClass, className ?? ""].filter(Boolean).join(" ");
  return (
    <RNText
      accessibilityRole={headings.has(variant) ? "header" : undefined}
      maxFontSizeMultiplier={maxScale[variant]}
      className={classes}
      {...props}
    />
  );
}
