// Regenerates the app images in assets/ from assets/mark.svg and the design tokens, with the
// Playwright Chromium the e2e tests already use: `make app-icons` from the repo root.
import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "@playwright/test";
import { colors } from "../../../packages/ui/src/tokens.ts";

const { light } = colors;
const asset = (name) => new URL(`../assets/${name}`, import.meta.url);
const mark = readFileSync(asset("mark.svg"), "utf8");

// `height` is the mark's share of the canvas. Android masks the adaptive layers down to a circle
// of 66/108 (61%) of their size: at 46% the leaf tips stay inside it.
const images = [
  { name: "icon.png", size: 1024, height: 0.58, color: light.bandAccent, background: light.band },
  { name: "adaptive-foreground.png", size: 1024, height: 0.46, color: light.bandAccent },
  { name: "adaptive-monochrome.png", size: 1024, height: 0.46, color: "#FFFFFF" },
  // Rounded, on its own forest tile: reads on light and dark browser tabs alike.
  { name: "favicon.png", size: 192, height: 0.7, color: light.bandAccent, background: light.band, radius: 22 },
];

const browser = await chromium.launch();
const page = await browser.newPage();
for (const { name, size, height, color, background = "transparent", radius = 0 } of images) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(`<!doctype html><style>
    body { margin: 0; }
    div { display: grid; place-items: center; height: 100vh; color: ${color}; background: ${background}; border-radius: ${radius}%; }
    svg { height: ${height * size}px; }
  </style><div>${mark}</div>`);
  // Chromium writes an opaque screenshot as RGB (no alpha channel), which Apple requires.
  writeFileSync(asset(name), await page.screenshot({ omitBackground: background === "transparent" || radius > 0 }));
  console.log(name);
}
await browser.close();
