import { contrastRatio, relativeLuminance } from "../src/contrast";
import { ecoRisePreset, colorClassNames } from "../src/tailwind";
import { avatarPalette, colorVariables, colors, contrastPairs, hexToRgbChannels, spacing, type ColorScheme } from "../src/tokens";

const schemes: ColorScheme[] = ["light", "dark"];

describe("contrast maths", () => {
  it("matches the WCAG reference values", () => {
    expect(relativeLuminance("#000000")).toBe(0);
    expect(relativeLuminance("#FFFFFF")).toBe(1);
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21, 5);
    expect(contrastRatio("#777777", "#FFFFFF")).toBeCloseTo(4.48, 2);
  });
});

describe.each(schemes)("%s theme", (scheme) => {
  it.each(contrastPairs.map((pair) => [pair.foreground, pair.background, pair.minimum] as const))(
    "%s on %s meets %s:1",
    (foreground, background, minimum) => {
      expect(contrastRatio(colors[scheme][foreground], colors[scheme][background])).toBeGreaterThanOrEqual(minimum);
    },
  );

  it("gives every initials colour AA text", () => {
    for (const { background, foreground } of avatarPalette[scheme]) {
      expect(contrastRatio(foreground, background)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("publishes every role as a CSS variable", () => {
    const variables = colorVariables(scheme);
    expect(Object.keys(variables)).toHaveLength(Object.keys(colors[scheme]).length);
    expect(variables["--color-surface-elevated"]).toBe(hexToRgbChannels(colors[scheme].surfaceElevated));
  });
});

describe("tokens", () => {
  it("both themes define the same roles", () => {
    expect(Object.keys(colors.dark).sort()).toEqual(Object.keys(colors.light).sort());
  });

  it("spacing is on the 4 px grid", () => {
    for (const value of Object.values(spacing)) expect(value % 4).toBe(0);
  });

  it("converts hex to channels and refuses anything else", () => {
    expect(hexToRgbChannels("#1F2A24")).toBe("31 42 36");
    expect(() => hexToRgbChannels("red")).toThrow();
  });

  it("the Tailwind preset only has token colours, all as variables", () => {
    const names = Object.keys(ecoRisePreset.theme.colors).filter((name) => name !== "transparent");
    expect(names.sort()).toEqual(Object.keys(colorClassNames).sort());
    for (const value of Object.values(ecoRisePreset.theme.colors)) {
      expect(value === "transparent" || value.startsWith("rgb(var(--color-")).toBe(true);
    }
  });
});
