// app.json and index.html can't import the design tokens: this keeps their colours equal to them.
// The images they name must exist, and the store icon must be what Apple accepts.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { colors } from "@ecorise/ui/tokens";
import { expo } from "../app.json";

const root = join(__dirname, "..");

/** Width, height and colour type (2 = RGB, 6 = RGBA) from a PNG's header. */
function png(path: string) {
  const bytes = readFileSync(join(root, path));
  expect(bytes.subarray(1, 4).toString("latin1")).toBe("PNG");
  return { width: bytes.readUInt32BE(16), height: bytes.readUInt32BE(20), colorType: bytes[25], transparent: bytes.includes("tRNS") };
}

describe("app config", () => {
  it("uses the tokens' colours", () => {
    expect(expo.android.adaptiveIcon.backgroundColor).toBe(colors.light.band);
    expect(expo.web.themeColor).toBe(colors.light.band);
    expect(expo.web.backgroundColor).toBe(colors.light.surface);
    const html = readFileSync(join(root, "public/index.html"), "utf8");
    expect(html).toContain(`<meta name="theme-color" media="(prefers-color-scheme: dark)" content="${colors.dark.band}" />`);
  });

  it("the icon is 1024 x 1024 with no alpha channel", () => {
    expect(png(expo.icon)).toEqual({ width: 1024, height: 1024, colorType: 2, transparent: false });
  });

  it("the Android layers are square and transparent, and the favicon exists", () => {
    const { foregroundImage, monochromeImage } = expo.android.adaptiveIcon;
    for (const layer of [foregroundImage, monochromeImage]) expect(png(layer)).toMatchObject({ width: 1024, height: 1024, colorType: 6 });
    expect(existsSync(join(root, expo.web.favicon))).toBe(true);
  });

  it("the images' source is still the app's own sprout mark", () => {
    const shapes = [...readFileSync(join(root, "assets/mark.svg"), "utf8").matchAll(/ d="([^"]+)"/g)].map((match) => match[1]);
    const icons = readFileSync(join(root, "../../packages/ui/src/components/Icons.tsx"), "utf8");
    expect(shapes).toHaveLength(3);
    for (const shape of shapes) expect(icons).toContain(`d="${String(shape)}"`);
  });
});
