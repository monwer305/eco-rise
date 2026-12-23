// Tailwind for NativeWind: the EcoRise preset replaces Tailwind's scales with the tokens from
// @ecorise/ui (a TypeScript file; Tailwind loads it with jiti), so only token classes exist.
const { ecoRisePreset } = require("@ecorise/ui/tailwind");

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{ts,tsx}", "./src/**/*.{ts,tsx}", "../../packages/ui/src/**/*.{ts,tsx}"],
  presets: [require("nativewind/preset"), ecoRisePreset],
};
