// Metro: Expo's defaults (they understand the pnpm workspace) plus NativeWind, which compiles
// global.css with the Tailwind preset from @ecorise/ui.
const { getDefaultConfig } = require("expo/metro-config");
const { withNativeWind } = require("nativewind/metro");

const config = getDefaultConfig(__dirname);

module.exports = withNativeWind(config, { input: "./global.css" });
