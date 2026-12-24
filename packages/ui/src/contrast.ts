// WCAG 2.x relative luminance and contrast ratio, used to check the tokens (not by eye).

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** Relative luminance of a `#RRGGBB` colour, 0 (black) to 1 (white). */
export function relativeLuminance(hex: string): number {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match?.[1]) throw new Error(`Not a #RRGGBB colour: ${hex}`);
  const value = Number.parseInt(match[1], 16);
  return 0.2126 * channel((value >> 16) & 255) + 0.7152 * channel((value >> 8) & 255) + 0.0722 * channel(value & 255);
}

/** Contrast ratio between two colours, 1 to 21. AA needs 4.5 for text, 3 for large text and UI. */
export function contrastRatio(a: string, b: string): number {
  const [lighter, darker] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x) as [number, number];
  return (lighter + 0.05) / (darker + 0.05);
}

/** `top` laid at `opacity` (0 to 1) over `bottom`, as `#RRGGBB`: a translucent shape's real colour. */
export function blend(top: string, bottom: string, opacity: number): string {
  const parse = (hex: string) => {
    const match = /^#([0-9a-f]{6})$/i.exec(hex);
    if (!match?.[1]) throw new Error(`Not a #RRGGBB colour: ${hex}`);
    const value = Number.parseInt(match[1], 16);
    return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
  };
  const [a, b] = [parse(top), parse(bottom)];
  return `#${a.map((channel, index) => Math.round(channel * opacity + (b[index] ?? 0) * (1 - opacity)).toString(16).padStart(2, "0")).join("").toUpperCase()}`;
}
