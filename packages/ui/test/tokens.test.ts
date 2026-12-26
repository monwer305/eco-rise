import { blend, contrastRatio, relativeLuminance } from "../src/contrast";
import { ecoRisePreset, colorClassNames } from "../src/tailwind";
import { activityTile, colorVariables, colors, contrastPairs, hexToRgbChannels, layerPairs, meadowScene, shadows, spacing, tintRoles, typeScale, type ColorScheme } from "../src/tokens";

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

  it("checks text over the soft colour field at both ends of its gradient", () => {
    for (const background of ["fieldFrom", "fieldTo"] as const) {
      expect(contrastPairs.some((pair) => pair.foreground === "text" && pair.background === background)).toBe(true);
    }
  });

  it("checks the page canvas at both ends: text, muted text and links", () => {
    for (const background of ["canvasFrom", "canvasTo"] as const) {
      for (const foreground of ["text", "textMuted", "accent"] as const) {
        expect(contrastPairs.some((pair) => pair.foreground === foreground && pair.background === background && pair.minimum === 4.5)).toBe(true);
      }
    }
  });

  it.each(layerPairs[scheme].map((pair) => [pair.layer, pair.background] as const))("%s reads apart from %s (1.2:1)", (layer, background) => {
    expect(contrastRatio(colors[scheme][layer], colors[scheme][background])).toBeGreaterThanOrEqual(1.2);
  });

  it("checks the selected segment's fill against both tracks it sits on, and its label", () => {
    for (const background of ["surfaceSunken", "bandTrack"] as const) {
      expect(contrastPairs.some((pair) => pair.foreground === "selected" && pair.background === background && pair.minimum >= 3)).toBe(true);
    }
    expect(contrastPairs.some((pair) => pair.foreground === "onSelected" && pair.background === "selected" && pair.minimum === 4.5)).toBe(true);
    // The band's track is a light pill: its unselected labels are `text`, never `onBand`.
    expect(contrastPairs.some((pair) => pair.foreground === "text" && pair.background === "bandTrack" && pair.minimum === 4.5)).toBe(true);
  });

  it("checks the goal bar's done part on its track and the card, and the track apart from the card", () => {
    for (const background of ["goalTrack", "surfaceElevated"] as const) {
      expect(contrastPairs.some((pair) => pair.foreground === "goalFill" && pair.background === background && pair.minimum >= 3)).toBe(true);
    }
    expect(contrastPairs.some((pair) => pair.foreground === "goalTrack" && pair.background === "surfaceElevated" && pair.minimum >= 1.2)).toBe(true);
  });

  it("keeps the fainter sprouts on the middle hill at 3:1, also where the far hill shows through", () => {
    const { bandAccent, meadowMid, meadowFar } = colors[scheme];
    for (const behind of [meadowMid, meadowFar]) {
      expect(contrastRatio(blend(bandAccent, behind, meadowScene.opacity.farSprout), meadowMid)).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(["sky", "sun", "leaf", "green"] as const)("keeps an activity tile's words and picture clear on its %s tint", (tint) => {
    const { text, textMuted, [tintRoles[tint].icon]: ink, [tintRoles[tint].background]: tile } = colors[scheme];
    const { disc, hill } = activityTile.opacity;
    const onDisc = blend(ink, tile, disc);
    // A long title can stand on the hill, the disc, and where they overlap. The category is only ever on the tile.
    for (const behind of [tile, onDisc, blend(ink, tile, hill), blend(ink, onDisc, hill)]) expect(contrastRatio(text, behind)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(textMuted, tile)).toBeGreaterThanOrEqual(4.5);
    for (const behind of [onDisc, blend(ink, onDisc, hill)]) expect(contrastRatio(ink, behind)).toBeGreaterThanOrEqual(3);
  });

  it("publishes every role as a CSS variable", () => {
    const variables = colorVariables(scheme);
    expect(Object.keys(variables)).toHaveLength(Object.keys(colors[scheme]).length);
    expect(variables["--color-surface-elevated"]).toBe(hexToRgbChannels(colors[scheme].surfaceElevated));
  });
});

describe("cards apart from the page", () => {
  it("dark: by their fill", () => {
    expect(layerPairs.dark).toEqual([
      { layer: "surfaceElevated", background: "canvasFrom" },
      { layer: "surfaceElevated", background: "canvasTo" },
    ]);
  });

  it("light: by a hairline that shows on both the page and the card, and a shadow", () => {
    expect(layerPairs.light).toEqual([
      { layer: "borderSubtle", background: "canvasFrom" },
      { layer: "borderSubtle", background: "canvasTo" },
      { layer: "borderSubtle", background: "surfaceElevated" },
    ]);
    const opacities = [...shadows.light.card.matchAll(/rgba\(19, 42, 11, ([\d.]+)\)/g)].map((match) => Number(match[1]));
    expect(opacities).toHaveLength(2);
    for (const opacity of opacities) expect(opacity).toBeGreaterThanOrEqual(0.05);
  });
});

describe("tokens", () => {
  it("both themes define the same roles", () => {
    expect(Object.keys(colors.dark).sort()).toEqual(Object.keys(colors.light).sort());
  });

  it("blends a colour at an opacity over another", () => {
    expect(blend("#FFFFFF", "#000000", 0.5)).toBe("#808080");
    expect(blend("#9FE870", "#163300", 0)).toBe("#163300");
    expect(blend("#9FE870", "#163300", 1)).toBe("#9FE870");
  });

  it("the hero step is the largest, a phone size below it", () => {
    expect(typeScale.hero.fontSize).toBe(60);
    expect(typeScale.heroPhone.fontSize).toBe(52);
    expect(typeScale.heroPhone.fontSize).toBeGreaterThan(typeScale.display.fontSize);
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
