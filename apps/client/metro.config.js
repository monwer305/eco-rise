// Metro: Expo's defaults (they understand the pnpm workspace) plus NativeWind, which compiles
// global.css with the Tailwind preset from @ecorise/ui. A production bundle needs an https
// gateway URL (api-url.js).
const { getDefaultConfig } = require("expo/metro-config");
const { withNativeWind } = require("nativewind/metro");
const { apiUrlProblem } = require("./api-url");

const problem = apiUrlProblem({
  url: process.env.EXPO_PUBLIC_API_URL,
  production: process.env.NODE_ENV === "production",
  allowLocal: process.env.ECORISE_LOCAL_API === "1",
});
if (problem) {
  // The message is the whole story: no stack trace.
  console.error(`\n${problem}\n`);
  process.exit(1);
}

const config = getDefaultConfig(__dirname);

module.exports = withNativeWind(config, { input: "./global.css" });
